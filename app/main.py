from __future__ import annotations

import shutil
import uuid
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, File, HTTPException, UploadFile
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from .agent import AgentError, ModelAPIError, run_real_agent
from .config import BASE_DIR, EXPORT_DIR, UPLOAD_DIR, settings
from .db import (
    add_source, append_event, create_task, get_task, init_db, list_sources, list_task_items, list_tasks,
    replace_task_items, update_task, update_task_item,
)
from .exporter import write_exports
from .logic import execution_plan, generate_plan, plan_to_task_items, run_offline
from .schemas import TaskCreate, TaskItemUpdate, URLSourceCreate
from .security import SafeFetchError, validate_public_url

@asynccontextmanager
async def lifespan(app: FastAPI):
    UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
    EXPORT_DIR.mkdir(parents=True, exist_ok=True)
    init_db()
    yield


app = FastAPI(title='赛研智办', version='1.0.0', lifespan=lifespan)
STATIC_DIR = BASE_DIR / 'static'
app.mount('/static', StaticFiles(directory=STATIC_DIR), name='static')


@app.get('/')
def index():
    return FileResponse(STATIC_DIR / 'index.html')


@app.get('/api/health')
def health():
    return {'ok': True, 'app': settings.app_name}


@app.get('/api/config/status')
def config_status():
    return {
        'real_mode_ready': settings.real_mode_ready,
        'search_ready': settings.search_ready,
        'search_provider': settings.search_provider if settings.search_ready else None,
        'model_configured': bool(settings.model),
        'model_name': settings.model or None,
        'max_agent_steps': settings.max_agent_steps,
        'max_model_requests': settings.max_model_requests,
        'max_search_requests': settings.max_search_requests,
        'max_page_requests': settings.max_page_requests,
        'finalization_max_attempts': settings.finalization_max_attempts,
        'request_timeout_seconds': settings.request_timeout_seconds,
        'max_upload_mb': settings.max_upload_mb,
        'provider_quota_note': '仅能显示本任务实际请求次数/Token（若提供方返回 usage）和本地限制；模型服务商账户剩余额度未知，不会编造。',
    }


@app.post('/api/tasks')
def create_task_api(payload: TaskCreate):
    task_id = uuid.uuid4().hex
    data = payload.model_dump()
    task = create_task(task_id, payload.title.strip() or '竞赛检索任务', payload.mode, data)
    append_event(task_id, {'type':'task','name':'任务创建','status':'done','detail':f"运行模式：{'离线示例' if payload.mode=='offline' else '真实模式'}"})
    return get_task(task_id)


@app.get('/api/tasks')
def list_tasks_api():
    return {'tasks': list_tasks()}


@app.get('/api/tasks/{task_id}')
def get_task_api(task_id: str):
    task = get_task(task_id)
    if not task:
        raise HTTPException(404, '任务不存在')
    task['sources'] = list_sources(task_id)
    task['task_items'] = list_task_items(task_id)
    return task


@app.post('/api/tasks/{task_id}/sources/url')
def add_url_source(task_id: str, payload: URLSourceCreate):
    task = get_task(task_id)
    if not task:
        raise HTTPException(404, '任务不存在')
    try:
        validate_public_url(payload.url)
    except SafeFetchError as exc:
        raise HTTPException(400, str(exc)) from exc
    source_id = uuid.uuid4().hex
    add_source({
        'id': source_id, 'task_id': task_id, 'kind':'url', 'label': payload.label or payload.url,
        'url': payload.url, 'status':'ready', 'meta':{'notice':'仅登记公开网址；真实执行时由安全网页读取工具访问。'}
    })
    append_event(task_id, {'type':'source','name':'添加官方网址','status':'done','detail':payload.url})
    return {'source_id': source_id}


@app.post('/api/tasks/{task_id}/sources/upload')
async def upload_source(task_id: str, file: UploadFile = File(...)):
    task = get_task(task_id)
    if not task:
        raise HTTPException(404, '任务不存在')
    suffix = Path(file.filename or '').suffix.lower()
    allowed = {'.pdf','.txt','.md','.markdown'}
    if suffix not in allowed:
        raise HTTPException(415, '仅支持文本型 PDF、TXT、Markdown。')
    data = await file.read(settings.max_upload_mb * 1024 * 1024 + 1)
    if len(data) > settings.max_upload_mb * 1024 * 1024:
        raise HTTPException(413, f'文件超过 {settings.max_upload_mb} MB 限制。')
    source_id = uuid.uuid4().hex
    safe_file = UPLOAD_DIR / f'{source_id}{suffix}'
    safe_file.write_bytes(data)
    add_source({
        'id':source_id, 'task_id':task_id, 'kind':'file', 'label':Path(file.filename or 'upload').name,
        'file_path':str(safe_file), 'status':'uploaded', 'meta':{'size_bytes':len(data), 'extension':suffix}
    })
    append_event(task_id, {'type':'source','name':'上传赛事通知','status':'done','detail':f'{Path(file.filename or "upload").name}，{len(data)} bytes'})
    return {'source_id':source_id, 'filename':Path(file.filename or 'upload').name}


@app.post('/api/tasks/{task_id}/run')
def run_task(task_id: str):
    task = get_task(task_id)
    if not task:
        raise HTTPException(404, '任务不存在')
    req = task['request']
    mode = req.get('mode', task.get('mode'))
    update_task(task_id, status='running')
    try:
        if mode == 'offline':
            append_event(task_id, {'type':'agent','name':'离线示例执行','status':'running','detail':'读取明确标注的模拟赛事数据；不调用模型、不访问实时互联网'})
            result = run_offline(req['profile'], req.get('natural_language',''))
            usage = {'model_requests':0,'tool_calls':0,'prompt_tokens':0,'completion_tokens':0,'total_tokens':0,'token_usage_available':False,'search_requests':0,'page_requests':0}
            append_event(task_id, {'type':'agent','name':'离线资格筛选与计划生成','status':'done','detail':'已用本地规则完成，不冒充真实模型调用'})
        elif mode == 'real':
            result, usage = run_real_agent(task_id, req)
        else:
            raise AgentError(f'未知运行模式：{mode}')
    except ModelAPIError as exc:
        update_task(task_id, status='error')
        append_event(task_id, {'type':'error','name':f'模型接口错误（{exc.category}）','status':'error','detail':str(exc)})
        raise HTTPException(502, str(exc)) from exc
    except AgentError as exc:
        update_task(task_id, status='error')
        append_event(task_id, {'type':'error','name':'执行停止','status':'error','detail':str(exc)})
        raise HTTPException(400, str(exc)) from exc
    except Exception as exc:
        update_task(task_id, status='error')
        append_event(task_id, {'type':'error','name':'未预期错误','status':'error','detail':str(exc)})
        raise HTTPException(500, f'执行失败：{exc}') from exc

    update_task(task_id, result=result, usage=usage, status='done')
    return get_task_api(task_id)


@app.post('/api/tasks/{task_id}/prepare/{competition_index}')
def prepare_competition(task_id: str, competition_index: int):
    task = get_task(task_id)
    if not task or not task.get('result'):
        raise HTTPException(404, '任务结果不存在')
    comps = task['result'].get('competitions',[])
    if competition_index < 0 or competition_index >= len(comps):
        raise HTTPException(404, '赛事序号不存在')
    comp = comps[competition_index]
    plan = comp.get('plan') or generate_plan(comp, task['request']['profile'])
    comp['plan'] = plan
    result = task['result']
    result['competitions'] = comps
    update_task(task_id, result=result)
    items = plan_to_task_items(plan)
    replace_task_items(task_id, comp.get('name','未命名赛事'), items)
    append_event(task_id, {'type':'tool','name':'generate_preparation_plan','status':'done','detail':f"已为 {comp.get('name','赛事')} 生成并保存本地任务清单"})
    return {'plan':plan, 'task_items':list_task_items(task_id)}


@app.patch('/api/tasks/{task_id}/task-items/{item_id}')
def set_task_item(task_id: str, item_id: str, payload: TaskItemUpdate):
    if not update_task_item(task_id, item_id, payload.status):
        raise HTTPException(404, '任务项不存在')
    return {'ok':True, 'task_items':list_task_items(task_id)}


@app.post('/api/tasks/{task_id}/exports')
def export_task(task_id: str):
    task = get_task(task_id)
    if not task or not task.get('result'):
        raise HTTPException(400, '任务尚无可导出的结果')
    paths = write_exports(task)
    append_event(task_id, {'type':'tool','name':'export_results','status':'done','detail':'已实际生成 Markdown、CSV、JSON、计划文件和 ZIP 参赛准备包'})
    return {'files': {k: f'/api/download/{v.name}' for k,v in paths.items()}}


@app.get('/api/download/{filename}')
def download(filename: str):
    safe = Path(filename).name
    path = EXPORT_DIR / safe
    if not path.exists() or not path.is_file():
        raise HTTPException(404, '文件不存在')
    return FileResponse(path, filename=path.name, media_type='application/octet-stream')
