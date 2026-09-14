from __future__ import annotations

import json
import sqlite3
import threading
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from .config import DB_PATH

_lock = threading.RLock()


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _connect() -> sqlite3.Connection:
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(DB_PATH, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute('PRAGMA foreign_keys=ON')
    return conn


def init_db() -> None:
    with _lock, _connect() as conn:
        conn.executescript(
            '''
            CREATE TABLE IF NOT EXISTS tasks (
                id TEXT PRIMARY KEY,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                title TEXT NOT NULL,
                mode TEXT NOT NULL,
                status TEXT NOT NULL,
                request_json TEXT NOT NULL,
                result_json TEXT,
                events_json TEXT NOT NULL DEFAULT '[]',
                usage_json TEXT NOT NULL DEFAULT '{}'
            );
            CREATE TABLE IF NOT EXISTS sources (
                id TEXT PRIMARY KEY,
                task_id TEXT NOT NULL,
                kind TEXT NOT NULL,
                label TEXT,
                url TEXT,
                file_path TEXT,
                content TEXT,
                status TEXT NOT NULL,
                meta_json TEXT NOT NULL DEFAULT '{}',
                created_at TEXT NOT NULL,
                FOREIGN KEY(task_id) REFERENCES tasks(id) ON DELETE CASCADE
            );
            CREATE TABLE IF NOT EXISTS task_items (
                id TEXT PRIMARY KEY,
                task_id TEXT NOT NULL,
                competition_name TEXT NOT NULL,
                title TEXT NOT NULL,
                due_date TEXT,
                status TEXT NOT NULL DEFAULT 'todo',
                created_at TEXT NOT NULL,
                FOREIGN KEY(task_id) REFERENCES tasks(id) ON DELETE CASCADE
            );
            CREATE TABLE IF NOT EXISTS url_cache (
                url TEXT PRIMARY KEY,
                final_url TEXT NOT NULL,
                content TEXT NOT NULL,
                content_type TEXT,
                fetched_at TEXT NOT NULL,
                meta_json TEXT NOT NULL DEFAULT '{}'
            );
            '''
        )


def create_task(task_id: str, title: str, mode: str, request_data: dict[str, Any]) -> dict[str, Any]:
    now = utc_now()
    with _lock, _connect() as conn:
        conn.execute(
            'INSERT INTO tasks(id,created_at,updated_at,title,mode,status,request_json) VALUES(?,?,?,?,?,?,?)',
            (task_id, now, now, title, mode, 'created', json.dumps(request_data, ensure_ascii=False)),
        )
    return get_task(task_id)


def get_task(task_id: str) -> dict[str, Any] | None:
    with _lock, _connect() as conn:
        row = conn.execute('SELECT * FROM tasks WHERE id=?', (task_id,)).fetchone()
    return _task_row(row) if row else None


def list_tasks(limit: int = 30) -> list[dict[str, Any]]:
    with _lock, _connect() as conn:
        rows = conn.execute('SELECT * FROM tasks ORDER BY created_at DESC LIMIT ?', (limit,)).fetchall()
    return [_task_row(r) for r in rows]


def _task_row(row: sqlite3.Row) -> dict[str, Any]:
    data = dict(row)
    data['request'] = json.loads(data.pop('request_json') or '{}')
    data['result'] = json.loads(data.pop('result_json') or 'null')
    data['events'] = json.loads(data.pop('events_json') or '[]')
    data['usage'] = json.loads(data.pop('usage_json') or '{}')
    return data


def update_task(task_id: str, **fields: Any) -> None:
    allowed = {'title', 'mode', 'status'}
    values: dict[str, Any] = {}
    for k, v in fields.items():
        if k in allowed:
            values[k] = v
        elif k == 'result':
            values['result_json'] = json.dumps(v, ensure_ascii=False)
        elif k == 'events':
            values['events_json'] = json.dumps(v, ensure_ascii=False)
        elif k == 'usage':
            values['usage_json'] = json.dumps(v, ensure_ascii=False)
        elif k == 'request':
            values['request_json'] = json.dumps(v, ensure_ascii=False)
    values['updated_at'] = utc_now()
    clause = ','.join(f'{k}=?' for k in values)
    params = list(values.values()) + [task_id]
    with _lock, _connect() as conn:
        conn.execute(f'UPDATE tasks SET {clause} WHERE id=?', params)


def append_event(task_id: str, event: dict[str, Any]) -> None:
    task = get_task(task_id)
    if not task:
        return
    events = task['events']
    event = {'time': utc_now(), **event}
    events.append(event)
    update_task(task_id, events=events)


def add_source(source: dict[str, Any]) -> None:
    with _lock, _connect() as conn:
        conn.execute(
            '''INSERT INTO sources(id,task_id,kind,label,url,file_path,content,status,meta_json,created_at)
               VALUES(?,?,?,?,?,?,?,?,?,?)''',
            (
                source['id'], source['task_id'], source['kind'], source.get('label'), source.get('url'),
                source.get('file_path'), source.get('content'), source.get('status', 'ready'),
                json.dumps(source.get('meta', {}), ensure_ascii=False), utc_now(),
            ),
        )


def update_source(source_id: str, **fields: Any) -> None:
    allowed = {'label','url','file_path','content','status'}
    values = {k: v for k, v in fields.items() if k in allowed}
    if 'meta' in fields:
        values['meta_json'] = json.dumps(fields['meta'], ensure_ascii=False)
    if not values:
        return
    clause = ','.join(f'{k}=?' for k in values)
    with _lock, _connect() as conn:
        conn.execute(f'UPDATE sources SET {clause} WHERE id=?', (*values.values(), source_id))


def get_source(source_id: str) -> dict[str, Any] | None:
    with _lock, _connect() as conn:
        row = conn.execute('SELECT * FROM sources WHERE id=?', (source_id,)).fetchone()
    return _source_row(row) if row else None


def list_sources(task_id: str) -> list[dict[str, Any]]:
    with _lock, _connect() as conn:
        rows = conn.execute('SELECT * FROM sources WHERE task_id=? ORDER BY created_at', (task_id,)).fetchall()
    return [_source_row(r) for r in rows]


def _source_row(row: sqlite3.Row) -> dict[str, Any]:
    d = dict(row)
    d['meta'] = json.loads(d.pop('meta_json') or '{}')
    return d


def cache_get(url: str) -> dict[str, Any] | None:
    with _lock, _connect() as conn:
        row = conn.execute('SELECT * FROM url_cache WHERE url=?', (url,)).fetchone()
    if not row:
        return None
    d = dict(row)
    d['meta'] = json.loads(d.pop('meta_json') or '{}')
    return d


def cache_put(url: str, final_url: str, content: str, content_type: str, meta: dict[str, Any] | None = None) -> None:
    with _lock, _connect() as conn:
        conn.execute(
            '''INSERT INTO url_cache(url,final_url,content,content_type,fetched_at,meta_json)
               VALUES(?,?,?,?,?,?)
               ON CONFLICT(url) DO UPDATE SET final_url=excluded.final_url,content=excluded.content,
                 content_type=excluded.content_type,fetched_at=excluded.fetched_at,meta_json=excluded.meta_json''',
            (url, final_url, content, content_type, utc_now(), json.dumps(meta or {}, ensure_ascii=False)),
        )


def replace_task_items(task_id: str, competition_name: str, items: list[dict[str, Any]]) -> list[dict[str, Any]]:
    with _lock, _connect() as conn:
        conn.execute('DELETE FROM task_items WHERE task_id=? AND competition_name=?', (task_id, competition_name))
        now = utc_now()
        for item in items:
            conn.execute(
                'INSERT INTO task_items(id,task_id,competition_name,title,due_date,status,created_at) VALUES(?,?,?,?,?,?,?)',
                (item['id'], task_id, competition_name, item['title'], item.get('due_date'), item.get('status','todo'), now),
            )
    return list_task_items(task_id)


def list_task_items(task_id: str) -> list[dict[str, Any]]:
    with _lock, _connect() as conn:
        rows = conn.execute('SELECT * FROM task_items WHERE task_id=? ORDER BY due_date IS NULL,due_date,title', (task_id,)).fetchall()
    return [dict(r) for r in rows]


def update_task_item(task_id: str, item_id: str, status: str) -> bool:
    with _lock, _connect() as conn:
        cur = conn.execute('UPDATE task_items SET status=? WHERE id=? AND task_id=?', (status, item_id, task_id))
        return cur.rowcount > 0
