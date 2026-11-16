const app=window.ZhiApp;
const make=(tag,text,cls)=>{const el=document.createElement(tag);if(text!==undefined)el.textContent=text;if(cls)el.className=cls;return el;};
async function api(path,options={}){const token=app.token();if(!token)throw new Error('请先登录');const r=await fetch(app.apiBase+path,{...options,headers:{Authorization:`Bearer ${token}`,'Content-Type':'application/json'}});const data=await r.json();if(token!==app.token())throw new Error('账号已切换');if(!r.ok)throw new Error(data.detail||'操作失败');return data;}
const dialog=make('dialog',undefined,'workspace-dialog');dialog.setAttribute('aria-label','资料任务');
const heading=make('div',undefined,'dialog-heading'),title=make('h2','资料任务'),close=make('button','关闭','text-button');close.type='button';close.onclick=()=>dialog.close();heading.append(title,close);
const body=make('div',undefined,'note-dialog-body'),state=make('p'),progress=make('progress');progress.max=100;
const output=make('pre',undefined,'memory-original'),actions=make('div',undefined,'document-task-actions');body.append(state,progress,output,actions);dialog.append(heading,body);document.body.append(dialog);
let timer=null,current=null,base='',ticket=0;dialog.addEventListener('close',()=>{clearTimeout(timer);ticket++;});
const labels={queued:'等待处理',processing:'处理中',completed:'已完成',failed:'处理失败',cancelled:'已停止',needs_attention:'需要核对',parsing:'解析资料',embedding:'建立索引',graph:'构建图谱',summary:'整理摘要'};
const describe=value=>labels[value]||(/^summary_level_\d+$/.test(value||'')?`第${Number(value.split('_').at(-1))+1}层总结`:'');
window.addEventListener('workspace-user',()=>{dialog.close();output.textContent='';current=null;});
function control(label,callback){const b=make('button',label,'text-button');b.type='button';b.onclick=()=>Promise.resolve(callback()).catch(e=>app.toast(e.message));return b;}
async function show(job,index=false){clearTimeout(timer);current=job;base=index?'/api/knowledge/tasks':'/api/document-jobs';const own=++ticket;
 title.textContent=index?'资料处理':job.kind==='summary'?'全文总结':'图谱构建';if(!dialog.open)dialog.showModal();
 async function render(value){if(own!==ticket)return;current={...value,id:value.id||value.task_id,kind:index?'index':value.kind};const active=['queued','processing'].includes(current.status);
 state.dataset.status=current.status;state.textContent=`${describe(current.status)}${current.status==='processing'&&current.stage?' · '+describe(current.stage):''}${current.error_message?' · '+current.error_message:''}`;progress.value=current.progress||0;
 output.textContent=(current.source_current===false?'这是历史版本的结果，资料索引已变化，请结合当前原文核对。\n\n':'')+(current.result?.text|| (current.result?JSON.stringify(current.result,null,2):''));actions.replaceChildren();
 if(active)actions.append(control('停止后续处理',async()=>{await api(`${base}/${current.id}/cancel`,{method:'POST'});await poll();}));
 if(['failed','cancelled','needs_attention'].includes(current.status))actions.append(control('重试',async()=>{const unknown=current.requires_confirmation??current.status==='needs_attention';if(unknown&&!confirm('上次模型调用结果未知。请先核对；继续可能产生重复费用，是否确认重试？'))return;await api(`${base}/${current.id}/retry`,{method:'POST',body:JSON.stringify({acknowledge_unknown:unknown})});await poll();}));
 if(current.result)actions.append(control('下载结果',()=>{const text=current.result.text||JSON.stringify(current.result,null,2),url=URL.createObjectURL(new Blob([text],{type:'text/markdown;charset=utf-8'}));const a=make('a');a.href=url;a.download=`${current.kind}-${current.id}.md`;a.click();setTimeout(()=>URL.revokeObjectURL(url),1000);}));
 if(active)timer=setTimeout(poll,1500);
 }
 async function poll(){if(own!==ticket)return;clearTimeout(timer);try{const r=await api(`${base}/${current.id}`);await render(r.data||r);}catch(e){if(own===ticket){state.textContent=e.message;actions.replaceChildren(control('重新读取',poll));}}}
 await render(job);
}
async function start(id,kind){const estimate=await api(`/api/document-jobs/estimate/${id}?kind=${kind}`);if(!confirm(`${estimate.filename}\n共${estimate.source_chunks}个片段，首轮约${estimate.initial_calls}次调用。\n${estimate.notice}\n是否开始？`))return;const r=await api('/api/document-jobs',{method:'POST',body:JSON.stringify({document_id:id,kind,confirmed:true})});await show(r.data);}
const attached=new WeakSet();
function attach(){document.querySelectorAll('.knowledge-document[data-document-id]').forEach(card=>{if(attached.has(card))return;attached.add(card);const id=Number(card.dataset.documentId);const details=make('details',undefined,'document-operations');details.style.gridColumn='1 / -1';details.append(make('summary','资料操作'));
 const tools=make('div',undefined,'document-task-actions');tools.append(control('全文总结',()=>start(id,'summary')),control('构建图谱',()=>start(id,'graph')),control('任务与结果',async()=>{const r=await api(`/api/document-jobs?document_id=${id}`);if(!r.data.length)return app.toast('尚未创建总结或图谱任务');await show(r.data[0]);if(r.data.length>1){const select=make('select');select.setAttribute('aria-label','历史任务');for(const job of r.data){const o=make('option',`${job.kind} #${job.id} · ${job.status}`);o.value=job.id;select.append(o);}select.onchange=()=>show(r.data.find(j=>String(j.id)===select.value));actions.prepend(select);}}),control('处理状态',async()=>{const r=await api(`/api/knowledge/documents/${id}/processing`);if(r.data)await show(r.data,true);else app.toast('没有处理任务');}),control('重建检索索引',async()=>{if(!confirm('将按新切分规则重新建立检索索引，原文件保留；现有图谱需另行重建。是否继续？'))return;const r=await api(`/api/knowledge/documents/${id}/reindex`,{method:'POST'});await show(r.data,true);}));details.append(tools);details.addEventListener('click',e=>e.stopPropagation());card.append(details);});}
new MutationObserver(attach).observe(document.querySelector('#knowledge-list'),{childList:true,subtree:true});attach();
