let currentTaskId = null;
let polling = null;
const $ = id => document.getElementById(id);

function toast(msg, bad=false){
  const el=$('toast'); el.textContent=msg; el.classList.remove('hidden');
  el.style.background=bad?'#9f241b':'#101828'; setTimeout(()=>el.classList.add('hidden'),4200);
}
async function api(url, opts={}){
  const res=await fetch(url, opts); let data=null;
  try{data=await res.json()}catch{data={detail:await res.text()}}
  if(!res.ok) throw new Error(data.detail||`HTTP ${res.status}`);
  return data;
}
function selectedMode(){return document.querySelector('input[name="mode"]:checked').value}
function updateModeUI(){
  const real=selectedMode()==='real';
  $('sourceCard').classList.toggle('hidden',!real);
  const b=$('modeBanner');
  if(real){b.className='banner info'; b.innerHTML='<strong>真实模式</strong>：调用您服务端 .env 中配置的模型 API；搜索服务未配置时只使用您提供的官方网址/通知。';}
  else{b.className='banner warning'; b.innerHTML='<strong>离线示例，非实时检索</strong>：使用仓库内明确标注的模拟赛事数据，不调用模型 API。';}
}
function payload(){
  return {
    title:$('title').value||'竞赛检索任务', mode:selectedMode(),
    profile:{
      identity:$('identity').value, school:$('school').value, major:$('major').value, skills:$('skills').value,
      team_mode:$('teamMode').value, team_size:Number($('teamSize').value||1), has_advisor:$('advisor').value,
      interests:$('interests').value, weekly_hours:Number($('weeklyHours').value||0),
      registration_fee_budget:Number($('feeBudget').value||0), development_budget:Number($('devBudget').value||0),
      format_preference:$('formatPreference').value, region_limit:$('regionLimit').value,
      cash_prize_priority:$('cashPriority').checked, deadline_start:$('deadlineStart').value, deadline_end:$('deadlineEnd').value
    }, natural_language:$('naturalLanguage').value
  }
}
async function loadConfig(){
  try{
    const c=await api('/api/config/status');
    $('serverStatus').textContent=`模型：${c.real_mode_ready?'已配置':'未配置'} · 搜索：${c.search_ready?'已配置':'未配置'} · 最大模型请求 ${c.max_model_requests} · 超时 ${c.request_timeout_seconds}s`;
  }catch(e){$('serverStatus').textContent='配置状态读取失败'}
}
async function saveTask(){
  const data=await api('/api/tasks',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(payload())});
  currentTaskId=data.id; $('taskIdBadge').textContent=`任务 ${data.id.slice(0,8)}`; toast('任务已保存');
  await loadHistory(); await renderTask(await api(`/api/tasks/${currentTaskId}`)); return currentTaskId;
}
async function ensureTask(){if(!currentTaskId) await saveTask(); return currentTaskId}
async function runTask(){
  try{
    await ensureTask();
    $('runTaskBtn').disabled=true; $('runTaskBtn').textContent='执行中…';
    polling=setInterval(async()=>{try{renderEvents((await api(`/api/tasks/${currentTaskId}`)).events||[])}catch{}},900);
    const t=await api(`/api/tasks/${currentTaskId}/run`,{method:'POST'});
    clearInterval(polling); polling=null; await renderTask(t); await loadHistory(); toast('执行完成');
  }catch(e){if(polling)clearInterval(polling); polling=null; toast(e.message,true); try{await renderTask(await api(`/api/tasks/${currentTaskId}`))}catch{}}
  finally{$('runTaskBtn').disabled=false;$('runTaskBtn').textContent='开始执行'}
}
async function addUrl(){
  try{await ensureTask(); const url=$('sourceUrl').value.trim(); if(!url)throw new Error('请输入公开网址');
    await api(`/api/tasks/${currentTaskId}/sources/url`,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({url,label:''})});
    $('sourceUrl').value=''; await renderTask(await api(`/api/tasks/${currentTaskId}`)); toast('网址已添加');
  }catch(e){toast(e.message,true)}
}
async function uploadFile(){
  try{await ensureTask(); const f=$('sourceFile').files[0]; if(!f)throw new Error('请选择 PDF/TXT/Markdown 文件');
    const fd=new FormData();fd.append('file',f); await api(`/api/tasks/${currentTaskId}/sources/upload`,{method:'POST',body:fd});
    $('sourceFile').value=''; await renderTask(await api(`/api/tasks/${currentTaskId}`)); toast('通知已上传');
  }catch(e){toast(e.message,true)}
}
function esc(v){return String(v??'').replace(/[&<>"]/g,ch=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[ch]))}
function localDateTime(value){
  if(!value)return'未提供';
  const d=new Date(value); if(Number.isNaN(d.getTime()))return String(value);
  const pad=n=>String(n).padStart(2,'0');
  return `${d.getFullYear()}-${pad(d.getMonth()+1)}-${pad(d.getDate())} ${pad(d.getHours())}:${pad(d.getMinutes())}`;
}
function localClock(value){
  if(!value)return'';
  const d=new Date(value); if(Number.isNaN(d.getTime()))return String(value).slice(11,19);
  const pad=n=>String(n).padStart(2,'0');
  return `${pad(d.getHours())}:${pad(d.getMinutes())}:${pad(d.getSeconds())}`;
}
function statusClass(s){if(s==='推荐')return'recommended';if(s==='有条件推荐')return'conditional';if(s==='不符合')return'rejected';return'unknown'}
function boolText(v){if(v===true)return'需要';if(v===false)return'不需要';return'未确认'}
function rewardText(p){if(!p)return'未公布';return `现金：${p.cash??'未公布'}；算力：${p.compute??'未公布'}；代金券：${p.voucher??'未公布'}；实物：${p.physical??'未公布'}`}
function renderPlan(plan=[]){$('executionPlan').innerHTML=plan.length?plan.map((s,i)=>`<div class="plan-step"><div class="plan-num">${i+1}</div><div><strong>${esc(s.name)}</strong><span>${esc(s.description)}</span></div></div>`).join(''):'<div class="empty">暂无计划。</div>'}
function renderUsage(u={}){const tokens=(u.model_requests>0&&u.token_usage_available===false)?'不可用':(u.total_tokens||0);$('usageStats').innerHTML=`<div><strong>${u.model_requests||0}</strong><span>模型请求</span></div><div><strong>${u.tool_calls||0}</strong><span>工具调用</span></div><div><strong>${tokens}</strong><span>Token</span></div>`}
function renderEvents(events=[]){
  $('eventLog').innerHTML=events.length?events.map(e=>`<div class="event"><div class="time">${esc(localClock(e.time))}</div><strong>${esc(e.name)}</strong><div class="status ${esc(e.status)}">${esc(e.status)}</div><div>${esc(e.detail)}</div></div>`).join(''):'<div class="empty">暂无执行事件。</div>';
  $('eventLog').scrollTop=$('eventLog').scrollHeight;
}
function listHtml(items,empty='无'){return (items&&items.length)?`<ul>${items.map(x=>`<li>${esc(x)}</li>`).join('')}</ul>`:`<span class="muted">${empty}</span>`}
function renderCompetitions(comps=[]){
  $('competitionList').innerHTML=comps.length?comps.map((c,i)=>{
    const evidence=(c.sources||[]).map(s=>`<div>来源：${s.url?`<a href="${esc(s.url)}" target="_blank" rel="noopener noreferrer">${esc(s.url)}</a>`:esc(s.source_id?`上传来源 ${s.source_id}`:'未提供来源标识')}<br>查询时间：${esc(localDateTime(s.retrieved_at))}<br>短证据：${esc(s.evidence||'未提供')}</div>`).join('<hr>');
    return `<article class="competition">
      <div class="competition-top"><div><h3>${esc(c.name)}</h3><div class="muted">${esc(c.organizer||'主办方未确认')}</div><div class="badges"><span class="badge ${statusClass(c.match_status)}">${esc(c.match_status||'未评估')}</span><span class="badge">${esc(c.format||'形式未确认')}</span>${c.registration_open===false?'<span class="badge rejected">报名已过期</span>':''}</div></div><div class="score">${esc(c.fit_score??'—')}<small>适配分 / 非获奖概率</small></div></div>
      <div class="facts"><div class="fact"><b>报名截止</b><span>${esc(c.registration_deadline||'未确认')}</span></div><div class="fact"><b>作品截止</b><span>${esc(c.submission_deadline||'未确认')}</span></div><div class="fact"><b>团队人数</b><span>${esc(c.team?`${c.team.min??'?'}-${c.team.max??'?'} 人`:'未确认')}</span></div><div class="fact"><b>指导教师</b><span>${esc(boolText(c.advisor_required))}</span></div><div class="fact"><b>报名费</b><span>${esc(c.registration_fee===null||c.registration_fee===undefined?'未公布/未确认':c.registration_fee+' 元')}</span></div><div class="fact"><b>地点/形式</b><span>${esc(c.location||c.format||'未确认')}</span></div><div class="fact"><b>获奖席位</b><span>${esc(c.award_slots||'未公布')}</span></div><div class="fact"><b>奖励拆分</b><span>${esc(rewardText(c.prizes))}</span></div></div>
      <div class="detail-grid"><div class="detail-box"><h4>推荐理由</h4>${listHtml(c.reasons)}</div><div class="detail-box"><h4>硬性不符合项</h4>${listHtml(c.blockers)}</div><div class="detail-box"><h4>待核验事项</h4>${listHtml(c.unconfirmed)}</div><div class="detail-box"><h4>来源冲突</h4>${listHtml(c.conflicts)}</div></div>
      <div class="evidence"><strong>来源证据</strong><br>${evidence||'未提供来源证据'}</div>
      <div class="competition-actions"><button class="btn secondary" onclick="prepare(${i})">生成/保存参赛计划</button></div>
    </article>`
  }).join(''):'<div class="empty">没有赛事结果。</div>'
}
function renderSources(sources=[]){$('sourceList').innerHTML=sources.map(s=>`<div class="source-item"><strong>${esc(s.kind==='url'?'公开网址':'上传文件')}</strong> · ${esc(s.label||s.url||'')} · 状态 ${esc(s.status)}</div>`).join('')}
function renderTaskItems(items=[]){
  $('taskItems').innerHTML=items.length?items.map(x=>`<div class="task-row"><span>${esc(x.due_date||'待定')}</span><strong>${esc(x.title)}</strong><select onchange="updateItem('${x.id}',this.value)"><option value="todo" ${x.status==='todo'?'selected':''}>待办</option><option value="doing" ${x.status==='doing'?'selected':''}>进行中</option><option value="done" ${x.status==='done'?'selected':''}>已完成</option></select></div>`).join(''):'<div class="empty">选择赛事并生成参赛计划后显示。</div>'
}
async function updateItem(id,status){try{const r=await api(`/api/tasks/${currentTaskId}/task-items/${id}`,{method:'PATCH',headers:{'Content-Type':'application/json'},body:JSON.stringify({status})});renderTaskItems(r.task_items)}catch(e){toast(e.message,true)}}
async function prepare(index){try{const r=await api(`/api/tasks/${currentTaskId}/prepare/${index}`,{method:'POST'});renderTaskItems(r.task_items);toast('参赛计划已生成并保存为本地任务')}catch(e){toast(e.message,true)}}
async function doExport(){
  try{const r=await api(`/api/tasks/${currentTaskId}/exports`,{method:'POST'}); const labels={markdown:'Markdown 调研报告',csv:'CSV 对比表',json:'JSON 结构化结果',plan:'参赛计划/材料草稿',zip:'ZIP 参赛准备包'};
    $('exportLinks').innerHTML=Object.entries(r.files).map(([k,v])=>`<a href="${esc(v)}" download>${esc(labels[k]||k)}</a>`).join('');toast('导出文件已实际生成');
  }catch(e){toast(e.message,true)}
}
async function renderTask(t){
  if(!t)return; currentTaskId=t.id; $('taskIdBadge').textContent=`任务 ${t.id.slice(0,8)} · ${t.status}`;
  renderEvents(t.events||[]); renderSources(t.sources||[]); renderUsage(t.usage||{}); renderTaskItems(t.task_items||[]);
  if(t.result){renderPlan(t.result.execution_plan||[]);renderCompetitions(t.result.competitions||[]);$('summaryBox').classList.remove('hidden');$('summaryBox').textContent=t.result.summary||'';$('exportBtn').disabled=false;}
  else{renderPlan([]);$('competitionList').innerHTML='<div class="empty">执行后展示赛事结果。</div>';$('summaryBox').classList.add('hidden');$('exportBtn').disabled=true;}
}
async function loadHistory(){
  try{const r=await api('/api/tasks');$('historyList').innerHTML=(r.tasks||[]).map(t=>`<div class="history-item" onclick="openTask('${t.id}')"><strong>${esc(t.title)}</strong><span>${esc(t.mode)} · ${esc(t.status)} · ${esc(localDateTime(t.created_at))}</span></div>`).join('')||'<div class="empty">暂无历史任务</div>'}catch{}
}
async function openTask(id){try{await renderTask(await api(`/api/tasks/${id}`));toast('已读取历史任务')}catch(e){toast(e.message,true)}}
function resetTask(){currentTaskId=null;$('taskIdBadge').textContent='尚未创建任务';$('eventLog').innerHTML='<div class="empty">暂无执行事件。</div>';$('competitionList').innerHTML='<div class="empty">执行后展示赛事结果。</div>';$('taskItems').innerHTML='<div class="empty">选择赛事并生成参赛计划后显示。</div>';$('exportLinks').innerHTML='';$('exportBtn').disabled=true;renderPlan([]);renderUsage({});$('summaryBox').classList.add('hidden');$('sourceList').innerHTML='';toast('已切换为新任务')}

document.querySelectorAll('input[name="mode"]').forEach(x=>x.addEventListener('change',()=>{updateModeUI();resetTask()}));
$('saveTaskBtn').addEventListener('click',()=>saveTask().catch(e=>toast(e.message,true)));
$('runTaskBtn').addEventListener('click',runTask);$('addUrlBtn').addEventListener('click',addUrl);$('uploadBtn').addEventListener('click',uploadFile);$('exportBtn').addEventListener('click',doExport);$('newTaskBtn').addEventListener('click',resetTask);
updateModeUI();loadConfig();loadHistory();
