from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path
from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent
load_dotenv(BASE_DIR / '.env')


def _int(name: str, default: int) -> int:
    try:
        return int(os.getenv(name, default))
    except (TypeError, ValueError):
        return default


def _bool(name: str, default: bool = False) -> bool:
    value = os.getenv(name)
    if value is None:
        return default
    return value.strip().lower() in {'1', 'true', 'yes', 'on'}


@dataclass(frozen=True)
class Settings:
    app_name: str = os.getenv('APP_NAME', '赛研智办')
    host: str = os.getenv('HOST', '127.0.0.1')
    port: int = _int('PORT', 8000)
    api_base_url: str = os.getenv('API_BASE_URL', 'https://api.openai.com/v1').rstrip('/')
    api_key: str = os.getenv('API_KEY', '')
    model: str = os.getenv('MODEL', '')
    search_provider: str = os.getenv('SEARCH_PROVIDER', 'tavily').lower()
    search_api_key: str = os.getenv('SEARCH_API_KEY', '')
    max_agent_steps: int = _int('MAX_AGENT_STEPS', 8)
    max_model_requests: int = _int('MAX_MODEL_REQUESTS', 8)
    request_timeout_seconds: int = _int('REQUEST_TIMEOUT_SECONDS', 45)
    model_max_tokens: int = _int('MODEL_MAX_TOKENS', 1536)
    finalization_max_tokens: int = _int('FINALIZATION_MAX_TOKENS', 3072)
    finalization_max_attempts: int = _int('FINALIZATION_MAX_ATTEMPTS', 2)
    model_disable_thinking: bool = _bool('MODEL_DISABLE_THINKING', False)
    model_extra_body_json: str = os.getenv('MODEL_EXTRA_BODY_JSON', '').strip()
    max_page_excerpt_chars: int = _int('MAX_PAGE_EXCERPT_CHARS', 6000)
    max_search_requests: int = _int('MAX_SEARCH_REQUESTS', 4)
    max_page_requests: int = _int('MAX_PAGE_REQUESTS', 4)
    max_tool_message_chars: int = _int('MAX_TOOL_MESSAGE_CHARS', 8000)
    max_finalization_evidence_chars: int = _int('MAX_FINALIZATION_EVIDENCE_CHARS', 24000)
    max_upload_mb: int = _int('MAX_UPLOAD_MB', 5)
    max_web_bytes: int = _int('MAX_WEB_BYTES', 1_500_000)
    max_redirects: int = _int('MAX_REDIRECTS', 4)

    @property
    def real_mode_ready(self) -> bool:
        return bool(self.api_key and self.model)

    @property
    def search_ready(self) -> bool:
        return bool(self.search_provider and self.search_api_key)


settings = Settings()
DB_PATH = BASE_DIR / 'data' / 'saiyan.db'
EXPORT_DIR = BASE_DIR / 'exports'
UPLOAD_DIR = BASE_DIR / 'uploads'
SAMPLE_DATA_PATH = BASE_DIR / 'sample_data' / 'competitions.json'
