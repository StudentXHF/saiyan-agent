from __future__ import annotations

import ipaddress
import socket
from urllib.parse import urljoin, urlparse

import httpx
from bs4 import BeautifulSoup
from pypdf import PdfReader
from io import BytesIO

from .config import settings
from .db import cache_get, cache_put, utc_now


class SafeFetchError(RuntimeError):
    pass


def _is_public_ip(ip: str) -> bool:
    obj = ipaddress.ip_address(ip)
    return not (
        obj.is_private or obj.is_loopback or obj.is_link_local or obj.is_multicast
        or obj.is_reserved or obj.is_unspecified
    )


def validate_public_url(url: str) -> str:
    p = urlparse(url)
    if p.scheme not in {'http', 'https'}:
        raise SafeFetchError('只允许公开 HTTP/HTTPS 地址。')
    if not p.hostname:
        raise SafeFetchError('网址缺少有效主机名。')
    host = p.hostname.lower().strip('.')
    if host in {'localhost', 'localhost.localdomain'}:
        raise SafeFetchError('已阻止 localhost。')
    try:
        infos = socket.getaddrinfo(host, p.port or (443 if p.scheme == 'https' else 80), type=socket.SOCK_STREAM)
    except socket.gaierror as exc:
        raise SafeFetchError(f'域名解析失败：{exc}') from exc
    ips = {info[4][0] for info in infos}
    if not ips or any(not _is_public_ip(ip) for ip in ips):
        raise SafeFetchError('该地址解析到私有、回环、链路本地、保留或不可公开访问的 IP，已阻止。')
    return url


def _extract_pdf_text(data: bytes) -> tuple[str, dict]:
    try:
        reader = PdfReader(BytesIO(data))
        texts = [(page.extract_text() or '') for page in reader.pages]
        text = '\n\n'.join(texts).strip()
        meta = {'pages': len(reader.pages), 'likely_scanned': len(text) < max(60, len(reader.pages) * 15)}
        return text, meta
    except Exception as exc:
        raise SafeFetchError(f'PDF 解析失败：{exc}') from exc


def fetch_public_text(url: str, use_cache: bool = True) -> dict:
    validate_public_url(url)
    if use_cache:
        cached = cache_get(url)
        if cached:
            return {
                'url': url,
                'final_url': cached['final_url'],
                'content': cached['content'],
                'content_type': cached.get('content_type') or '',
                'cached': True,
                'meta': cached.get('meta', {}),
                'fetched_at': cached['fetched_at'],
            }

    current = url
    headers = {'User-Agent': 'SaiYanAgent/1.0 (+local competition research tool)'}
    with httpx.Client(timeout=settings.request_timeout_seconds, follow_redirects=False, headers=headers) as client:
        for _ in range(settings.max_redirects + 1):
            validate_public_url(current)
            try:
                with client.stream('GET', current) as resp:
                    if 300 <= resp.status_code < 400 and resp.headers.get('location'):
                        current = urljoin(current, resp.headers['location'])
                        continue
                    resp.raise_for_status()
                    content_type = resp.headers.get('content-type', '').lower()
                    data = b''
                    for chunk in resp.iter_bytes():
                        data += chunk
                        if len(data) > settings.max_web_bytes:
                            raise SafeFetchError(f'网页内容超过 {settings.max_web_bytes} 字节限制。')
                    break
            except httpx.TimeoutException as exc:
                raise SafeFetchError('网页读取超时。') from exc
            except httpx.HTTPError as exc:
                raise SafeFetchError(f'网页读取失败：{exc}') from exc
        else:
            raise SafeFetchError('网页重定向次数过多。')

    meta: dict = {}
    if 'pdf' in content_type or current.lower().endswith('.pdf'):
        text, meta = _extract_pdf_text(data)
    else:
        # 不执行网页脚本，仅将 HTML 当作外部数据提取可见文本。
        decoded = data.decode('utf-8', errors='replace')
        if 'html' in content_type or '<html' in decoded[:1000].lower():
            soup = BeautifulSoup(decoded, 'html.parser')
            for tag in soup(['script', 'style', 'noscript', 'template']):
                tag.decompose()
            text = '\n'.join(line.strip() for line in soup.get_text('\n').splitlines() if line.strip())
            title = soup.title.get_text(strip=True) if soup.title else ''
            meta['title'] = title
        else:
            text = decoded
    text = text[:250_000]
    fetched_at = utc_now()
    cache_put(url, current, text, content_type, meta)
    return {'url': url, 'final_url': current, 'content': text, 'content_type': content_type, 'cached': False, 'meta': meta, 'fetched_at': fetched_at}
