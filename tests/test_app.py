from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace

import httpx
import pytest
from fastapi.testclient import TestClient

import app.agent as agent_mod
import app.db as db_mod
import app.exporter as exporter_mod
import app.main as main_mod
from app.agent import LLMClient, ModelAPIError, ToolExecutor
from app.logic import run_offline
from app.security import SafeFetchError, validate_public_url


@pytest.fixture()
def client(tmp_path, monkeypatch):
    monkeypatch.setattr(db_mod, 'DB_PATH', tmp_path / 'test.db')
    monkeypatch.setattr(exporter_mod, 'EXPORT_DIR', tmp_path / 'exports')
    monkeypatch.setattr(main_mod, 'EXPORT_DIR', tmp_path / 'exports')
    monkeypatch.setattr(main_mod, 'UPLOAD_DIR', tmp_path / 'uploads')
    with TestClient(main_mod.app) as c:
        yield c


def payload(mode='offline', **profile_overrides):
    profile = {
        'identity':'研究生','school':'电子科技大学','major':'电子信息','skills':'Python AI应用 FastAPI',
        'team_mode':'个人','team_size':1,'has_advisor':'无','interests':'智能体 软件设计','weekly_hours':10,
        'registration_fee_budget':50,'development_budget':300,'format_preference':'线上优先','region_limit':'',
        'cash_prize_priority':True,'deadline_start':'','deadline_end':''
    }
    profile.update(profile_overrides)
    return {'title':'自动化验收任务','mode':mode,'profile':profile,'natural_language':'希望个人可完成，优先线上。'}


def create_and_run_offline(client):
    r = client.post('/api/tasks', json=payload())
    assert r.status_code == 200
    task_id = r.json()['id']
    r = client.post(f'/api/tasks/{task_id}/run')
    assert r.status_code == 200, r.text
    return task_id, r.json()


def test_offline_mode_no_key_completes_flow(client):
    task_id, task = create_and_run_offline(client)
    assert task['status'] == 'done'
    assert task['result']['realtime'] is False
    assert '离线示例' in task['result']['mode_label']
    assert task['usage']['model_requests'] == 0
    assert len(task['result']['competitions']) >= 4


def test_expired_competition_not_recommended():
    result = run_offline(payload()['profile'])
    expired = next(c for c in result['competitions'] if c['id'] == 'demo-expired-2026')
    assert expired['registration_open'] is False
    assert expired['match_status'] == '不符合'
    assert any('报名截止已过' in x for x in expired['blockers'])


def test_team_and_advisor_mismatch_detected():
    result = run_offline(payload()['profile'])
    comp = next(c for c in result['competitions'] if c['id'] == 'demo-team-required-2026')
    assert comp['match_status'] == '不符合'
    assert any('队伍人数不足' in x for x in comp['blockers'])
    assert any('指导教师' in x for x in comp['blockers'])


def test_unknown_prize_and_source_conflict_remain_uncertain():
    result = run_offline(payload()['profile'])
    comp = next(c for c in result['competitions'] if c['id'] == 'demo-conflict-2026')
    assert comp['prizes']['cash'] == '未公布'
    assert comp['conflicts']
    assert comp['unconfirmed']
    assert comp['match_status'] != '推荐'


def test_history_persists_and_reads(client):
    task_id, _ = create_and_run_offline(client)
    hist = client.get('/api/tasks').json()['tasks']
    assert any(t['id'] == task_id for t in hist)
    assert client.get(f'/api/tasks/{task_id}').status_code == 200


def test_exports_markdown_csv_json_zip(client, tmp_path):
    task_id, _ = create_and_run_offline(client)
    r = client.post(f'/api/tasks/{task_id}/exports')
    assert r.status_code == 200
    files = r.json()['files']
    assert set(files) == {'markdown','csv','json','plan','zip'}
    generated = list((tmp_path/'exports').iterdir())
    assert any(p.suffix == '.md' for p in generated)
    assert any(p.suffix == '.csv' for p in generated)
    assert any(p.suffix == '.json' for p in generated)
    assert any(p.suffix == '.zip' for p in generated)
    csv_file = next(p for p in generated if p.suffix == '.csv')
    assert csv_file.read_bytes().startswith(b'\xef\xbb\xbf')


def test_csv_formula_injection_guard():
    assert exporter_mod.csv_safe('=HYPERLINK("x")').startswith("'=")
    assert exporter_mod.csv_safe('+1+1').startswith("'+")


def test_private_and_local_urls_blocked():
    for url in ['http://127.0.0.1:8000', 'http://localhost', 'http://169.254.169.254/latest/meta-data']:
        with pytest.raises(SafeFetchError):
            validate_public_url(url)


def test_unsupported_upload_explained(client):
    task_id = client.post('/api/tasks', json=payload()).json()['id']
    r = client.post(f'/api/tasks/{task_id}/sources/upload', files={'file':('bad.exe', b'abc', 'application/octet-stream')})
    assert r.status_code == 415
    assert '仅支持' in r.json()['detail']


def test_real_mode_missing_api_key_is_explicit(client, monkeypatch):
    fake = SimpleNamespace(api_key='', model='', search_ready=False)
    monkeypatch.setattr(agent_mod, 'settings', fake)
    task_id = client.post('/api/tasks', json=payload(mode='real')).json()['id']
    r = client.post(f'/api/tasks/{task_id}/run')
    assert r.status_code == 502
    assert 'API_KEY' in r.json()['detail'] or 'MODEL' in r.json()['detail']


def test_model_timeout_is_explicit(monkeypatch):
    fake = SimpleNamespace(api_key='test-key', model='test-model', api_base_url='https://api.example/v1', request_timeout_seconds=1)
    monkeypatch.setattr(agent_mod, 'settings', fake)
    def boom(*a, **k):
        raise httpx.TimeoutException('timeout')
    monkeypatch.setattr(agent_mod.httpx, 'post', boom)
    with pytest.raises(ModelAPIError, match='超时'):
        LLMClient().complete([{'role':'user','content':'x'}])


def test_invalid_model_config_http_error_is_explicit(monkeypatch):
    fake = SimpleNamespace(api_key='bad-key', model='bad-model', api_base_url='https://api.example/v1', request_timeout_seconds=1)
    monkeypatch.setattr(agent_mod, 'settings', fake)
    class Resp:
        status_code=401
        text='invalid api key'
    monkeypatch.setattr(agent_mod.httpx, 'post', lambda *a, **k: Resp())
    with pytest.raises(ModelAPIError, match='HTTP 401'):
        LLMClient().complete([{'role':'user','content':'x'}])


def test_search_unavailable_degrades_without_fake_results(monkeypatch):
    fake = SimpleNamespace(search_api_key='', search_provider='tavily')
    monkeypatch.setattr(agent_mod, 'settings', fake)
    tool = ToolExecutor('task-x', payload()['profile'])
    r = tool.search_competitions('AI competition')
    assert r['status'] == 'unavailable'
    assert '不会假装' in r['message']


def test_frontend_contains_no_secret_literal():
    static = Path(__file__).resolve().parents[1] / 'static'
    text = ''.join(p.read_text(encoding='utf-8') for p in static.glob('*.*') if p.suffix in {'.html','.js','.css'})
    import re
    assert not re.search(r'sk-[A-Za-z0-9_-]{20,}', text)
    assert 'YOUR_API_KEY_HERE' not in text


def test_frontend_converts_utc_timestamps_to_browser_local_time():
    app_js = (Path(__file__).resolve().parents[1] / 'static' / 'app.js').read_text(encoding='utf-8')
    assert 'function localDateTime(value)' in app_js
    assert 'localDateTime(t.created_at)' in app_js
    assert 'localClock(e.time)' in app_js
    assert 'localDateTime(s.retrieved_at)' in app_js


def test_failed_real_task_persists_observed_usage(client, monkeypatch):
    settings = SimpleNamespace(
        api_key='test-key', model='test-model', api_base_url='https://model.example/v1',
        search_ready=True, search_api_key='search-key', search_provider='tavily',
        request_timeout_seconds=1, model_max_tokens=512, model_disable_thinking=False,
        finalization_max_tokens=1024, finalization_max_attempts=2,
        model_extra_body_json='', max_agent_steps=4, max_model_requests=4,
        max_search_requests=1, max_page_requests=1, max_tool_message_chars=4000,
        max_finalization_evidence_chars=8000, max_page_excerpt_chars=2000,
    )
    monkeypatch.setattr(agent_mod, 'settings', settings)

    class NoToolsClient:
        def __init__(self):
            pass

        def complete(self, *args, **kwargs):
            return {'choices': [{'message': {'role': 'assistant', 'content': '普通文本'}}]}

    monkeypatch.setattr(agent_mod, 'LLMClient', NoToolsClient)
    task_id = client.post('/api/tasks', json=payload(mode='real')).json()['id']
    response = client.post(f'/api/tasks/{task_id}/run')
    assert response.status_code == 502
    saved = client.get(f'/api/tasks/{task_id}').json()
    assert saved['status'] == 'error'
    assert saved['usage']['model_requests'] == 1
    assert saved['usage']['tool_calls'] == 0
    assert saved['usage']['token_usage_available'] is False
