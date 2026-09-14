from __future__ import annotations

import csv
import io
import json
import re
import zipfile
from pathlib import Path
from typing import Any

from .config import EXPORT_DIR


def safe_name(value: str) -> str:
    value = re.sub(r'[^\w\-\u4e00-\u9fff]+', '_', value, flags=re.UNICODE).strip('_')
    return value[:60] or 'task'


def csv_safe(value: Any) -> str:
    s = '' if value is None else (json.dumps(value, ensure_ascii=False) if isinstance(value, (dict,list)) else str(value))
    # 防止 Excel/表格软件公式注入。
    if s.lstrip().startswith(('=','+','-','@','\t','\r')):
        return "'" + s
    return s


def render_report(task: dict[str, Any]) -> str:
    result = task.get('result') or {}
    req = task.get('request') or {}
    lines = [
        f"# {task.get('title','赛研智办调研报告')}", '',
        f"- 运行模式：{result.get('mode_label', task.get('mode'))}",
        f"- 是否实时：{'是' if result.get('realtime') else '否'}",
        f"- 任务创建：{task.get('created_at','')}", '',
        '## 用户条件', '', '```json', json.dumps(result.get('structured_conditions', req.get('profile',{})), ensure_ascii=False, indent=2), '```', '',
        '## 执行计划', ''
    ]
    for step in result.get('execution_plan', []):
        lines.append(f"- **{step.get('name','步骤')}**：{step.get('description','')}")
    lines += ['', '## 赛事对比', '']
    for i,c in enumerate(result.get('competitions', []),1):
        lines += [
            f"### {i}. {c.get('name','未命名')}",
            f"- 状态：{c.get('match_status','未评估')}；适配分：{c.get('fit_score','—')}（不是获奖概率）",
            f"- 主办方：{c.get('organizer','未确认')}",
            f"- 官网：{c.get('official_url','未确认')}",
            f"- 报名截止：{c.get('registration_deadline','未确认')}；作品截止：{c.get('submission_deadline','未确认')}",
            f"- 指导教师要求：{c.get('advisor_required','未确认')}；团队：{json.dumps(c.get('team',{}),ensure_ascii=False)}",
            f"- 报名费：{c.get('registration_fee','未确认')}",
            f"- 奖励：{json.dumps(c.get('prizes',{}),ensure_ascii=False)}",
            f"- 推荐理由：{'；'.join(c.get('reasons',[])) or '无'}",
            f"- 不符合项：{'；'.join(c.get('blockers',[])) or '无'}",
            f"- 待核验：{'；'.join(c.get('unconfirmed',[])) or '无'}",
            f"- 来源冲突：{'；'.join(c.get('conflicts',[])) or '无'}",
            '- 来源证据：'
        ]
        for s in c.get('sources',[]):
            lines.append(f"  - {s.get('url','未提供链接')} | 查询时间：{s.get('retrieved_at','未提供')} | 证据：{s.get('evidence','')}")
        lines.append('')
    lines += ['## 总结','', result.get('summary',''), '', '## 限制','']
    for x in result.get('limitations',[]):
        lines.append(f'- {x}')
    return '\n'.join(lines)


def render_plan(task: dict[str, Any]) -> str:
    result = task.get('result') or {}
    lines = ['# 参赛准备计划与材料草稿', '']
    for c in result.get('competitions', []):
        plan = c.get('plan') or {}
        if not plan:
            continue
        lines += [f"## {c.get('name','未命名赛事')}", '']
        for t in plan.get('tasks',[]):
            lines.append(f"- {t.get('date','待核验日期')}：{t.get('title','')}")
        lines += ['', '### 材料清单']
        for item in plan.get('materials_checklist',[]):
            lines.append(f'- [ ] {item}')
        lines += ['', '### 文案草稿']
        drafts = plan.get('drafts',{})
        lines += ['', drafts.get('team_intro',''), '', drafts.get('project_intro',''), '', '### 待联系/确认事项']
        for item in drafts.get('contact_items',[]):
            lines.append(f'- {item}')
        lines.append('')
    return '\n'.join(lines)


def write_exports(task: dict[str, Any]) -> dict[str, Path]:
    EXPORT_DIR.mkdir(parents=True, exist_ok=True)
    stem = f"{safe_name(task.get('title','task'))}_{task['id'][:8]}"
    report = EXPORT_DIR / f'{stem}_调研报告.md'
    csv_path = EXPORT_DIR / f'{stem}_赛事对比.csv'
    json_path = EXPORT_DIR / f'{stem}_结构化结果.json'
    plan = EXPORT_DIR / f'{stem}_参赛计划与材料草稿.md'
    bundle = EXPORT_DIR / f'{stem}_参赛准备包.zip'

    report.write_text(render_report(task), encoding='utf-8')
    plan.write_text(render_plan(task), encoding='utf-8')
    json_path.write_text(json.dumps({'task':task}, ensure_ascii=False, indent=2), encoding='utf-8')

    fields = ['name','organizer','official_url','match_status','fit_score','eligible_identities','team','advisor_required','registration_deadline','submission_deadline','format','location','registration_fee','prizes','award_slots','work_requirements','attachment_requirements','unconfirmed','conflicts']
    with csv_path.open('w', encoding='utf-8-sig', newline='') as f:
        writer = csv.DictWriter(f, fieldnames=fields)
        writer.writeheader()
        for c in (task.get('result') or {}).get('competitions',[]):
            writer.writerow({k: csv_safe(c.get(k)) for k in fields})

    with zipfile.ZipFile(bundle, 'w', zipfile.ZIP_DEFLATED) as z:
        for p in (report, csv_path, json_path, plan):
            z.write(p, arcname=p.name)
    return {'markdown':report, 'csv':csv_path, 'json':json_path, 'plan':plan, 'zip':bundle}
