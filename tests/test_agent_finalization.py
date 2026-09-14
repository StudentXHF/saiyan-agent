from __future__ import annotations

import json
from types import SimpleNamespace

import pytest

import app.agent as agent_mod


def profile() -> dict:
    return {
        'identity': '研究生', 'school': '电子科技大学', 'major': '电子信息',
        'skills': 'Python AI 智能体', 'team_mode': '个人', 'team_size': 1,
        'has_advisor': '无', 'interests': 'AI 软件设计', 'weekly_hours': 10,
        'registration_fee_budget': 0, 'development_budget': 100,
        'format_preference': '线上优先', 'region_limit': '',
        'cash_prize_priority': True, 'deadline_start': '', 'deadline_end': '',
    }


def request_data() -> dict:
    return {'profile': profile(), 'natural_language': '寻找仍可报名、适合个人参加的线上 AI 赛事。'}


def fake_settings(**overrides):
    values = {
        'api_key': 'test-key', 'model': 'test-model', 'api_base_url': 'https://model.example/v1',
        'search_ready': True, 'search_api_key': 'search-key', 'search_provider': 'tavily',
        'request_timeout_seconds': 1, 'model_max_tokens': 512, 'model_disable_thinking': False,
        'finalization_max_tokens': 1024, 'finalization_max_attempts': 2,
        'model_extra_body_json': '', 'max_agent_steps': 5, 'max_model_requests': 5,
        'max_search_requests': 2, 'max_page_requests': 2, 'max_tool_message_chars': 4000,
        'max_finalization_evidence_chars': 12000, 'max_page_excerpt_chars': 3000,
    }
    values.update(overrides)
    return SimpleNamespace(**values)


def tool_response(name: str, arguments: dict, call_id: str = 'call-1') -> dict:
    return {
        'choices': [{'message': {'role': 'assistant', 'content': '', 'tool_calls': [{
            'id': call_id, 'type': 'function',
            'function': {'name': name, 'arguments': json.dumps(arguments, ensure_ascii=False)},
        }]}}],
        'usage': {'prompt_tokens': 10, 'completion_tokens': 4, 'total_tokens': 14},
    }


def text_response(content: str) -> dict:
    return {
        'choices': [{'message': {'role': 'assistant', 'content': content}}],
        'usage': {'prompt_tokens': 8, 'completion_tokens': 6, 'total_tokens': 14},
    }


def final_result(*, deadline: str = '2099-12-31') -> dict:
    return {
        'competitions': [{
            'name': '真实测试赛事', 'organizer': '测试主办方',
            'official_url': 'https://competition.example/official',
            'eligible_identities': ['研究生'], 'team': {'min': 1, 'max': 1},
            'advisor_required': False, 'registration_deadline': deadline,
            'submission_deadline': '2099-12-31', 'format': 'online', 'location': '线上',
            'registration_fee': 0,
            'prizes': {'cash': '未公布', 'compute': '未公布', 'voucher': '未公布', 'physical': '未公布', 'other': '未公布'},
            'award_slots': '未公布', 'work_requirements': [], 'attachment_requirements': [],
            'sources': [{'url': 'https://competition.example/official', 'retrieved_at': '2099-01-01T00:00:00Z', 'evidence': '研究生可个人参赛'}],
            'unconfirmed': [], 'conflicts': [],
        }],
        'summary': '仅依据测试工具证据整理。', 'limitations': [],
    }


class FakeClient:
    responses: list[dict] = []
    calls: list[dict] = []

    def __init__(self):
        pass

    def complete(self, messages, tools=agent_mod._DEFAULT_TOOLS, tool_choice='auto', max_tokens=None):
        self.__class__.calls.append({'messages': messages, 'tools': tools, 'tool_choice': tool_choice, 'max_tokens': max_tokens})
        return self.__class__.responses.pop(0)


@pytest.fixture()
def agent_env(monkeypatch):
    FakeClient.responses = []
    FakeClient.calls = []
    monkeypatch.setattr(agent_mod, 'settings', fake_settings())
    monkeypatch.setattr(agent_mod, 'LLMClient', FakeClient)
    monkeypatch.setattr(agent_mod, 'list_sources', lambda task_id: [])
    monkeypatch.setattr(agent_mod, 'append_event', lambda *args, **kwargs: None)
    monkeypatch.setattr(agent_mod, 'update_task', lambda *args, **kwargs: None)

    def search(self, query, max_results=5):
        self.search_requests += 1
        return {
            'status': 'ok', 'retrieved_at': '2099-01-01T00:00:00Z',
            'results': [{'title': '真实测试赛事', 'url': 'https://competition.example/official', 'snippet': '研究生可个人参赛'}],
        }

    monkeypatch.setattr(agent_mod.ToolExecutor, 'search_competitions', search)


def test_first_response_without_tool_calls_fails_without_fake_results(agent_env):
    FakeClient.responses = [text_response(json.dumps(final_result(), ensure_ascii=False))]
    with pytest.raises(agent_mod.ModelAPIError) as caught:
        agent_mod.run_real_agent('task-1', request_data())
    assert caught.value.category == 'tools_unsupported'
    assert len(FakeClient.calls) == 1


def test_plain_json_after_real_tool_call_finalizes_without_extra_request(agent_env):
    FakeClient.responses = [
        tool_response('search_competitions', {'query': 'AI 赛事'}),
        text_response(json.dumps(final_result(), ensure_ascii=False)),
    ]
    result, usage = agent_mod.run_real_agent('task-2', request_data())
    assert result['realtime'] is True
    assert result['competitions'][0]['official_url'] == 'https://competition.example/official'
    assert usage['model_requests'] == 2
    assert usage['tool_calls'] == 1
    assert len(FakeClient.calls) == 2


def test_plain_language_after_evidence_triggers_no_tools_finalization(agent_env):
    FakeClient.responses = [
        tool_response('search_competitions', {'query': 'AI 赛事'}),
        text_response('我已经完成调研，下面准备总结。'),
        text_response(json.dumps(final_result(), ensure_ascii=False)),
    ]
    result, usage = agent_mod.run_real_agent('task-3', request_data())
    assert result['competitions']
    assert usage['model_requests'] == 3
    assert FakeClient.calls[-1]['tools'] is None
    assert FakeClient.calls[-1]['tool_choice'] is None


def test_invalid_finalization_json_has_clear_error(agent_env):
    FakeClient.responses = [
        tool_response('search_competitions', {'query': 'AI 赛事'}),
        text_response('调研完成。'),
        text_response('这不是 JSON'),
        text_response('仍然不是 JSON'),
    ]
    with pytest.raises(agent_mod.ModelAPIError) as caught:
        agent_mod.run_real_agent('task-4', request_data())
    assert caught.value.category == 'finalization_invalid_json'
    assert '不是有效 JSON' in str(caught.value)


def test_search_limit_prevents_another_network_request(monkeypatch):
    monkeypatch.setattr(agent_mod, 'settings', fake_settings(max_search_requests=1))
    calls = 0

    class Response:
        status_code = 200

        def raise_for_status(self):
            return None

        def json(self):
            return {'results': []}

    def post(*args, **kwargs):
        nonlocal calls
        calls += 1
        return Response()

    monkeypatch.setattr(agent_mod.httpx, 'post', post)
    executor = agent_mod.ToolExecutor('task-limit', profile())
    assert executor.search_competitions('first')['status'] == 'ok'
    assert executor.search_competitions('second')['status'] == 'limit_reached'
    assert calls == 1


def test_page_limit_prevents_another_fetch(monkeypatch):
    monkeypatch.setattr(agent_mod, 'settings', fake_settings(max_page_requests=1))
    calls = 0

    def fetch(url):
        nonlocal calls
        calls += 1
        return {
            'content': '报名截止 2099-12-31，研究生可个人参赛。', 'final_url': url,
            'content_type': 'text/html', 'fetched_at': '2099-01-01T00:00:00Z', 'meta': {},
        }

    monkeypatch.setattr(agent_mod, 'fetch_public_text', fetch)
    executor = agent_mod.ToolExecutor('task-page-limit', profile())
    assert executor.read_public_url('https://competition.example/one')['status'] == 'ok'
    assert executor.read_public_url('https://competition.example/two')['status'] == 'limit_reached'
    assert calls == 1


def test_late_steps_remove_exploration_tools():
    penultimate = {agent_mod._tool_name(tool) for tool in agent_mod.tools_for_step(6, 8)}
    final = {agent_mod._tool_name(tool) for tool in agent_mod.tools_for_step(7, 8)}
    exhausted = {agent_mod._tool_name(tool) for tool in agent_mod.tools_for_step(1, 8, search_exhausted=True, page_exhausted=True)}
    assert 'search_competitions' not in penultimate
    assert final == {'submit_results'}
    assert 'search_competitions' not in exhausted
    assert 'read_public_url' not in exhausted


def test_local_hard_rules_override_model_recommendation(agent_env):
    result_data = final_result(deadline='2020-01-01')
    result_data['competitions'][0]['match_status'] = '推荐'
    result_data['competitions'][0]['match_score'] = 99
    FakeClient.responses = [
        tool_response('search_competitions', {'query': 'AI 赛事'}),
        text_response(json.dumps(result_data, ensure_ascii=False)),
    ]
    result, _ = agent_mod.run_real_agent('task-hard-rule', request_data())
    competition = result['competitions'][0]
    assert competition['match_status'] == '不符合'
    assert competition['fit_score'] == 0
    assert any('报名截止已过' in item for item in competition['blockers'])


def test_untraceable_model_source_is_removed(agent_env):
    data = final_result()
    data['competitions'][0]['official_url'] = 'https://hallucinated.example/'
    data['competitions'][0]['sources'] = [{'url': 'https://hallucinated.example/', 'evidence': '虚构证据'}]
    FakeClient.responses = [
        tool_response('search_competitions', {'query': 'AI 赛事'}),
        text_response(json.dumps(data, ensure_ascii=False)),
    ]
    result, _ = agent_mod.run_real_agent('task-provenance', request_data())
    competition = result['competitions'][0]
    assert competition['official_url'] is None
    assert competition['sources'] == []
    assert any('无法追溯' in item or '可追溯' in item for item in competition['unconfirmed'])


def test_iso_datetime_deadline_is_checked_as_expired():
    from app.logic import match_competition

    competition = final_result(deadline='2020-01-01T23:59:59+08:00')['competitions'][0]
    checked = match_competition(competition, profile())
    assert checked['registration_open'] is False
    assert checked['match_status'] == '不符合'
    assert any('报名截止已过' in item for item in checked['blockers'])


def test_broad_student_identity_includes_graduate_student():
    from app.logic import match_competition

    competition = final_result()['competitions'][0]
    competition['eligible_identities'] = ['全国高校学生']
    checked = match_competition(competition, profile())
    assert not any('身份不符合' in item for item in checked['blockers'])
    assert any('身份条件匹配' in item for item in checked['reasons'])


def test_unknown_deadline_is_not_marked_open():
    from app.logic import match_competition

    competition = final_result()['competitions'][0]
    competition['registration_deadline'] = None
    checked = match_competition(competition, profile())
    assert checked['registration_open'] is None
    assert any('报名截止日期未确认' in item for item in checked['unconfirmed'])
