from __future__ import annotations

import json
import re
import uuid
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any

from .config import SAMPLE_DATA_PATH


def _parse_date(value: str | None) -> date | None:
    if not value:
        return None
    value = value.strip()
    # 模型常返回 ISO 8601 日期时间；硬规则只需要其中的日历日期。
    if re.match(r'^20\d{2}-\d{2}-\d{2}[T ]', value):
        value = value[:10]
    value = re.sub(r'^(20\d{2})年(\d{1,2})月(\d{1,2})日.*$', r'\1-\2-\3', value)
    for fmt in ('%Y-%m-%d', '%Y/%m/%d', '%Y.%m.%d'):
        try:
            return datetime.strptime(value, fmt).date()
        except ValueError:
            pass
    return None


def load_offline_samples() -> list[dict[str, Any]]:
    return json.loads(Path(SAMPLE_DATA_PATH).read_text(encoding='utf-8'))


def normalize_profile(profile: dict[str, Any], natural_language: str = '') -> dict[str, Any]:
    missing = []
    for field, label in [('school','学校'),('major','专业'),('skills','技能'),('interests','兴趣方向')]:
        if not str(profile.get(field, '')).strip():
            missing.append(label)
    if profile.get('has_advisor') == '不确定':
        missing.append('是否已有指导教师')
    return {
        **profile,
        'natural_language': natural_language,
        'missing_important_conditions': missing,
        'note': '缺失条件不会被自动补成“符合”；涉及资格时将标记信息不足或待核验。',
    }


def execution_plan(mode: str, has_sources: bool, search_ready: bool) -> list[dict[str, str]]:
    steps = [
        {'name':'理解需求', 'description':'结构化身份、团队、时间、预算、地域和奖金偏好'},
        {'name':'获取赛事信息', 'description':'离线模式读取模拟数据；真实模式按配置搜索，并读取用户提供的公开网址/文档'},
        {'name':'核验证据', 'description':'分离报名/作品截止，检查资格、团队、导师、费用、奖金类型、来源冲突与待核验事项'},
        {'name':'硬筛选与排序', 'description':'先判资格，再按技能、时间、成本、个人完成可行性、现金奖金确定性和线下负担解释排序'},
        {'name':'生成成果', 'description':'输出参赛计划、材料草稿、完整性检查，并支持 Markdown/CSV/JSON/ZIP 导出'},
    ]
    if mode == 'real' and not search_ready:
        steps[1]['description'] += '；当前未配置搜索服务，将只处理用户提供的官方网址或上传通知，不会假装联网搜索。'
    if mode == 'real' and not has_sources and not search_ready:
        steps[1]['description'] += ' 当前也没有来源，需先添加官方网址或上传通知后再运行。'
    return steps


def match_competition(comp: dict[str, Any], profile: dict[str, Any], today: date | None = None) -> dict[str, Any]:
    today = today or date.today()
    reasons: list[str] = []
    blockers: list[str] = []
    unknowns = list(comp.get('unconfirmed', []))

    raw_reg_deadline = comp.get('registration_deadline')
    raw_work_deadline = comp.get('submission_deadline')
    reg_deadline = _parse_date(str(raw_reg_deadline)) if raw_reg_deadline else None
    work_deadline = _parse_date(str(raw_work_deadline)) if raw_work_deadline else None
    if raw_reg_deadline and not reg_deadline:
        unknowns.append(f'报名截止日期格式或日期值无效：{raw_reg_deadline}')
    elif not raw_reg_deadline:
        unknowns.append('报名截止日期未确认')
    if raw_work_deadline and not work_deadline:
        unknowns.append(f'作品截止日期格式或日期值无效：{raw_work_deadline}')
    elif not raw_work_deadline:
        unknowns.append('作品截止日期未确认')
    if reg_deadline and reg_deadline < today:
        blockers.append(f'报名截止已过（{reg_deadline.isoformat()}）')

    user_start = _parse_date(profile.get('deadline_start'))
    user_end = _parse_date(profile.get('deadline_end'))
    if reg_deadline and user_start and reg_deadline < user_start:
        blockers.append(f'报名截止 {reg_deadline.isoformat()} 早于用户指定区间起点 {user_start.isoformat()}')
    if reg_deadline and user_end and reg_deadline > user_end:
        blockers.append(f'报名截止 {reg_deadline.isoformat()} 晚于用户指定区间终点 {user_end.isoformat()}')
    if (user_start or user_end) and not reg_deadline:
        unknowns.append('用户指定了报名截止区间，但赛事报名截止日期未确认')

    identities = [str(x) for x in (comp.get('eligible_identities') or []) if str(x).strip()]
    identity = str(profile.get('identity') or '').strip()
    school = str(profile.get('school') or '').strip()
    identity_text = '；'.join(identities)
    named_schools = set(re.findall(r'[\u4e00-\u9fff]{2,20}(?:大学|学院)', identity_text))
    school_mismatch = bool(named_schools and school and not any(name in school or school in name for name in named_schools))
    aliases = {
        '研究生': ('研究生', '硕士', '博士'),
        '本科生': ('本科生', '本科'),
        '专科生': ('专科生', '高职', '专科'),
        '高中生': ('高中生', '高中'),
    }
    identity_match = bool(identity and (identity in identity_text or any(token in identity_text for token in aliases.get(identity, ()))))
    if identity in {'研究生', '本科生', '专科生'} and any(token in identity_text for token in ('高校学生', '大学生', '在校学生', '全日制学生')):
        identity_match = True
    explicit_identity_terms = any(token in identity_text for token in ('研究生', '本科生', '专科生', '高职', '高中生', '教师'))
    if not identities:
        unknowns.append('参赛身份限制未确认')
    elif school_mismatch:
        blockers.append(f"学校范围不符合：赛事限定 {','.join(sorted(named_schools))}，用户学校为 {school}")
    elif identity_match:
        reasons.append('身份条件匹配')
    elif explicit_identity_terms:
        blockers.append(f"身份不符合：赛事允许 {','.join(identities)}，用户为 {identity}")
    else:
        unknowns.append(f"参赛身份描述无法由本地规则确定是否覆盖“{identity}”：{identity_text}")

    team = comp.get('team', {})
    size = int(profile.get('team_size') or 1)
    min_size, max_size = team.get('min'), team.get('max')
    if min_size is not None and size < min_size:
        blockers.append(f'队伍人数不足：至少 {min_size} 人')
    if max_size is not None and size > max_size:
        blockers.append(f'队伍人数超限：最多 {max_size} 人')
    if min_size is None or max_size is None:
        unknowns.append('团队人数上下限未完全确认')
    elif not blockers:
        reasons.append('团队人数在允许范围内')

    advisor = comp.get('advisor_required', 'unknown')
    has_advisor = profile.get('has_advisor')
    if advisor is True and has_advisor == '无':
        blockers.append('赛事要求指导教师，但当前填写为无指导教师')
    elif advisor is True and has_advisor == '不确定':
        unknowns.append('赛事要求指导教师，但用户是否已有指导教师尚不确定')
    elif advisor == 'unknown':
        unknowns.append('指导教师要求未确认')

    fee = comp.get('registration_fee')
    if isinstance(fee, (int, float)):
        if fee > float(profile.get('registration_fee_budget') or 0):
            blockers.append(f'报名费 {fee:g} 元超出预算')
        else:
            reasons.append('报名费在预算内')
    elif fee is None or str(fee).strip() in {'', '未公布', '未确认', 'unknown', 'null'}:
        unknowns.append('报名费未公布或未确认')

    comp_format = comp.get('format')
    if not comp_format:
        unknowns.append('线上/线下形式未确认')
    elif comp_format == 'offline' and profile.get('format_preference') == '线上优先':
        reasons.append('存在明确线下负担，与“线上优先”偏好不完全一致')
    else:
        reasons.append('参赛形式与偏好无明显冲突')

    region_limit = str(profile.get('region_limit') or '').strip()
    if region_limit and region_limit not in {'不限','无'}:
        tokens = [t for t in re.split(r'[/、,，\s]+', region_limit) if t]
        location_text = str(comp.get('location') or '')
        region_ok = False
        if comp_format == 'online' and any('线上' in t for t in tokens):
            region_ok = True
        if any(t in location_text for t in tokens if t != '线上'):
            region_ok = True
        if comp_format == 'offline' and not region_ok:
            blockers.append(f'线下地点“{location_text or "未确认"}”不满足用户地域限制“{region_limit}”')
        elif not comp_format and not location_text:
            unknowns.append('用户设置了地域限制，但赛事地点/形式未确认')

    skill_tokens = set(filter(None, re.split(r'[,，、\s]+', (profile.get('skills','') + ' ' + profile.get('interests','')).lower())))
    comp_text = ' '.join(comp.get('tags', [])).lower()
    matched = [t for t in skill_tokens if len(t) >= 2 and t in comp_text]
    if matched:
        reasons.append('技能/兴趣命中：' + '、'.join(matched[:5]))

    conflicts = comp.get('conflicts', [])
    if conflicts:
        unknowns.extend([f'来源冲突：{c}' for c in conflicts])

    prize = comp.get('prizes', {})
    if profile.get('cash_prize_priority'):
        if prize.get('cash') in (None, '', '未公布'):
            reasons.append('现金奖金金额未公布，现金确定性较低')
        else:
            reasons.append('存在明确现金奖金信息')

    if blockers:
        status = '不符合'
        score = 0
    elif unknowns:
        status = '信息不足' if len(unknowns) >= 2 else '有条件推荐'
        score = 58
    else:
        status = '推荐'
        score = 75
    score += min(15, len(matched) * 5)
    if comp.get('format') == 'offline' and profile.get('format_preference') == '线上优先':
        score -= 8
    if prize.get('cash') not in (None, '', '未公布') and profile.get('cash_prize_priority'):
        score += 5
    score = max(0, min(100, score))

    return {
        **comp,
        'match_status': status,
        'fit_score': score,
        'fit_score_note': '适配分仅用于条件匹配排序，不代表获奖概率。',
        'reasons': reasons,
        'blockers': blockers,
        'unconfirmed': sorted(set(unknowns)),
        'registration_open': None if reg_deadline is None else reg_deadline >= today,
        'days_to_registration_deadline': (reg_deadline - today).days if reg_deadline else None,
        'days_to_submission_deadline': (work_deadline - today).days if work_deadline else None,
    }


def generate_plan(comp: dict[str, Any], profile: dict[str, Any]) -> dict[str, Any]:
    deadline = _parse_date(comp.get('submission_deadline')) or _parse_date(comp.get('registration_deadline'))
    today = date.today()
    if deadline and deadline >= today:
        anchors = [
            (max(today, deadline - timedelta(days=14)), '核对资格、赛题与官方附件要求'),
            (max(today, deadline - timedelta(days=10)), '确定团队分工与项目范围，建立材料目录'),
            (max(today, deadline - timedelta(days=7)), '完成项目简介/团队介绍初稿并逐项补证据'),
            (max(today, deadline - timedelta(days=3)), '完成附件完整性检查、格式检查与演示材料'),
            (max(today, deadline - timedelta(days=1)), '最终复核报名与作品提交入口，保留提交凭证'),
        ]
    else:
        anchors = [(today, '先核验最新官方截止日期；当前无法形成可靠倒排计划')]

    checklist = [
        '官方报名入口与账号状态', '参赛资格证明/学生身份信息（如官方要求）', '团队成员信息',
        '指导教师信息（若要求）', '项目名称与项目简介', '作品说明/方案材料', '演示视频链接（若官方提交项要求）',
        '附件文件格式与大小', '最终提交状态截图或回执'
    ]
    draft = {
        'team_intro': '团队介绍草稿：本团队由【待填写：成员姓名/角色】组成，来自【待填写：学校/学院】。成员具备【待填写：已验证技能与分工】。指导教师：【待填写/若赛事不要求则删除】。',
        'project_intro': '项目简介草稿：【待填写：项目名称】面向【待填写：真实用户/场景】，通过【待填写：已实现的大模型/智能体能力】完成【待填写：端到端任务】，当前已实现功能包括【仅填写实际已完成内容】。',
        'contact_items': [
            '指导教师是否为强制要求（若来源未明确）',
            '报名截止与作品提交截止是否为两个不同时间点',
            '演示视频/附件是否必填、格式与大小限制',
            '奖项中的现金、算力、代金券、实物分别对应什么条件',
        ],
    }
    return {
        'competition_name': comp.get('name', '未命名赛事'),
        'deadline': deadline.isoformat() if deadline else None,
        'tasks': [{'date': d.isoformat(), 'title': t} for d,t in anchors],
        'materials_checklist': checklist,
        'drafts': draft,
        'warnings': ['所有待填写项必须由用户补充真实事实；系统不会虚构姓名、导师、队员或已实现功能。'],
    }


def run_offline(profile: dict[str, Any], natural_language: str = '') -> dict[str, Any]:
    normalized = normalize_profile(profile, natural_language)
    comps = [match_competition(c, profile) for c in load_offline_samples()]
    comps.sort(key=lambda x: (x['match_status'] == '不符合', -x['fit_score']))
    for comp in comps:
        comp['plan'] = generate_plan(comp, profile)
    return {
        'mode_label': '离线示例，非实时检索',
        'realtime': False,
        'structured_conditions': normalized,
        'execution_plan': execution_plan('offline', False, False),
        'competitions': comps,
        'summary': f'基于 {len(comps)} 条明确标注的模拟赛事数据完成资格筛选与适配排序；未访问实时互联网，也未调用大模型。',
        'limitations': ['模拟赛事仅用于演示功能，不应据此报名真实赛事。'],
    }


def plan_to_task_items(plan: dict[str, Any]) -> list[dict[str, Any]]:
    return [
        {'id': uuid.uuid4().hex, 'title': t['title'], 'due_date': t.get('date'), 'status': 'todo'}
        for t in plan.get('tasks', [])
    ]
