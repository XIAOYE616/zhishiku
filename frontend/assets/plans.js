const app = window.ZhiApp
const dialog = document.createElement('dialog')
dialog.className = 'plans-dialog'
dialog.setAttribute('aria-labelledby', 'plans-heading')
dialog.innerHTML = `<header class="plans-header"><h2 id="plans-heading">日程计划</h2><button class="plans-close" type="button" aria-label="关闭日程">×</button></header>
<p class="plans-subtitle">在网页安排计划、勾选完成，小屏幕日程页每分钟同步。设备当前绑定账号 10086。</p>
<div class="plans-tabs" role="tablist" aria-label="日程视图"><button type="button" role="tab" data-view="day" aria-selected="true">今日计划</button><button type="button" role="tab" data-view="done" aria-selected="false">昨日完成</button><input class="plans-date" type="date" aria-label="查看计划日期" required></div>
<form class="plans-form"><label class="plans-title-field">计划内容<input name="title" maxlength="160" placeholder="例如：复习 FastAPI，完成项目演示" required></label><label>计划日期<input name="planned_date" type="date" required></label><label>时间（可选）<input name="planned_time" type="time"></label><div class="plans-form-actions"><button type="submit">添加计划</button><button class="subtle-button plans-cancel-edit" type="button" hidden>取消编辑</button></div></form>
<p class="plans-status" role="status" aria-live="polite"></p><ul class="plans-list" aria-label="计划列表"></ul><p class="plans-footer">日期按北京时间计算。“昨日完成”依据实际勾选时间，不能通过修改计划日期补成昨天完成。</p>`
document.body.append(dialog)
const $ = s => dialog.querySelector(s)
const form = $('.plans-form'), list = $('.plans-list'), status = $('.plans-status'), dayInput = $('.plans-date')
let view = 'day', editing = null, data = null, sequence = 0
function chinaDay() {
  const parts = new Intl.DateTimeFormat('en', {timeZone:'Asia/Shanghai',year:'numeric',month:'2-digit',day:'2-digit'}).formatToParts(new Date())
  const value = kind => parts.find(p => p.type === kind).value
  return `${value('year')}-${value('month')}-${value('day')}`
}
function message(text, error = false) { status.textContent = text; status.dataset.error = String(error) }
function resetForm() { editing = null; form.reset(); form.elements.planned_date.value = dayInput.value || chinaDay(); $('button[type=submit]').textContent = '添加计划'; $('.plans-cancel-edit').hidden = true }
async function api(path = '', options = {}) {
  const token = app.token()
  if (!token) { dialog.close(); app.openLogin(); throw new Error('请先登录') }
  let response
  try { response = await fetch(`${app.apiBase}/api/plans${path}`, {...options,headers:{Authorization:`Bearer ${token}`,'Content-Type':'application/json'},cache:'no-store'}) }
  catch { throw new Error('无法连接服务器，改动尚未保存，请恢复网络后重试') }
  if (token !== app.token()) throw new Error('账号已切换，请重新打开日程')
  const payload = await response.json()
  if (response.status === 401) { dialog.close(); app.openLogin(); throw new Error('登录已过期，请重新登录') }
  if (!response.ok) throw new Error(typeof payload.detail === 'string' ? payload.detail : '保存失败，请检查输入后重试')
  return payload
}
async function load() {
  const ticket = ++sequence
  const snapshot = await api(`?day=${encodeURIComponent(dayInput.value)}`)
  if (ticket !== sequence || !dialog.open) return
  data = snapshot
  render()
}
function render() {
  list.replaceChildren()
  const rows = view === 'day' ? data.tasks : data.yesterday_completed
  form.hidden = view !== 'day'
  dayInput.hidden = view !== 'day'
  $('[data-view=day]').textContent = data.day === data.today ? '今日计划' : '所选日期计划'
  $('[data-view=done]').textContent = `昨日完成 · ${data.yesterday.slice(5)}`
  if (!rows.length) { const empty = document.createElement('li'); empty.className='plans-empty'; empty.textContent=view==='day'?'这一天还没有计划，添加第一项吧。':'昨天没有已完成的任务记录。'; list.append(empty) }
  for (const task of rows) {
    const row=document.createElement('li');row.className=`plans-task${task.completed_at?' completed':''}`
    const check=document.createElement('input');check.type='checkbox';check.checked=Boolean(task.completed_at);check.setAttribute('aria-label',`${task.completed_at?'取消完成':'完成'}：${task.title}`)
    check.addEventListener('change',async()=>{check.disabled=true;try{await api(`/${task.id}`,{method:'PATCH',body:JSON.stringify({base_revision:task.revision,completed:check.checked})});await load()}catch(e){check.checked=Boolean(task.completed_at);message(e.message,true)}finally{check.disabled=false}})
    const copy=document.createElement('div');copy.className='plans-task-copy'
    const title=document.createElement('span');title.className='plans-task-title';title.textContent=task.title
    const meta=document.createElement('small');meta.textContent=task.completed_at?`完成于 ${task.completed_at.slice(0,16).replace('T',' ')}`:(task.planned_time||'未设置具体时间')
    copy.append(title,meta)
    const actions=document.createElement('div');actions.className='plans-task-actions'
    const edit=document.createElement('button');edit.type='button';edit.textContent='编辑';edit.hidden=view!=='day'
    edit.onclick=()=>{editing=task;form.elements.title.value=task.title;form.elements.planned_date.value=task.planned_date;form.elements.planned_time.value=task.planned_time||'';$('button[type=submit]').textContent='保存修改';$('.plans-cancel-edit').hidden=false;form.elements.title.focus()}
    const remove=document.createElement('button');remove.type='button';remove.textContent='删除'
    remove.onclick=async()=>{if(!window.confirm(`删除计划“${task.title}”？`))return;remove.disabled=true;try{await api(`/${task.id}`,{method:'DELETE',body:JSON.stringify({base_revision:task.revision})});if(editing?.id===task.id)resetForm();await load()}catch(e){message(e.message,true);remove.disabled=false}}
    actions.append(edit,remove);row.append(check,copy,actions);list.append(row)
  }
  message(`共 ${rows.length} 项 · 已同步到服务器`)
}
form.addEventListener('submit',async e=>{e.preventDefault();const submit=$('button[type=submit]');submit.disabled=true;try{
  const payload={title:form.elements.title.value.trim(),planned_date:form.elements.planned_date.value,planned_time:form.elements.planned_time.value||null}
  if(editing)payload.base_revision=editing.revision
  await api(editing?`/${editing.id}`:'',{method:editing?'PATCH':'POST',body:JSON.stringify(payload)})
  dayInput.value=payload.planned_date;resetForm();await load()
}catch(error){message(error.message,true)}finally{submit.disabled=false}})
$('.plans-cancel-edit').onclick=resetForm
$('.plans-close').onclick=()=>dialog.close()
dialog.addEventListener('close',()=>{sequence++;list.replaceChildren();data=null;resetForm()})
dayInput.onchange=()=>{if(!dayInput.value)return;resetForm();load().catch(e=>message(e.message,true))}
dialog.querySelectorAll('[data-view]').forEach(tab=>tab.onclick=()=>{view=tab.dataset.view;dialog.querySelectorAll('[data-view]').forEach(t=>t.setAttribute('aria-selected',String(t===tab)));if(data)render()})
document.querySelector('#plans-nav').onclick=()=>{if(!app.token()){app.openLogin();return}dayInput.value=chinaDay();view='day';dialog.querySelectorAll('[data-view]').forEach(t=>t.setAttribute('aria-selected',String(t.dataset.view===view)));form.hidden=false;dayInput.hidden=false;resetForm();message('正在读取计划…');dialog.showModal();load().catch(e=>message(e.message,true))}
window.addEventListener('workspace-user',()=>{if(dialog.open)dialog.close();list.replaceChildren();data=null;resetForm()})
setInterval(()=>{if(dialog.open&&!editing)load().catch(e=>message(e.message,true))},5000)
