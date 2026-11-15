// Run with NODE_PATH pointing to a Playwright installation, against start_mobile.ps1.
const {chromium}=require('playwright');
const assert=require('node:assert/strict');
const fs=require('node:fs');
const path=require('node:path');
const output=path.resolve(__dirname,'../logs/mobile-check');fs.mkdirSync(output,{recursive:true});
const day=new Intl.DateTimeFormat('sv-SE',{timeZone:'Asia/Shanghai'}).format(new Date());
const source={filename:'项目设计说明.pdf',excerpt:'使用 FastAPI 与异步任务进行文档处理。',source_type:'file'};
const answer='## 让知识更有条理\n\n这是来自知识库的中文流式回答，包含 **重点总结** 和来源。\n\n```python\nprint("你好，智识库")\n```\n\n<script>window.pwned=true</script>';
(async()=>{
 const browser=await chromium.launch({headless:true,channel:'msedge'});const results=[];
 try{
 for(const width of [320,375,390,430]){
  const context=await browser.newContext({viewport:{width,height:844},deviceScaleFactor:1,isMobile:true,hasTouch:true});const page=await context.newPage();const errors=[];page.on('pageerror',e=>errors.push(e.message));
  let messages=[],conversations=[],tasks=[],documents=[],expired=false,broken=false,conflict=false,taskReads=0,modeBody=null,streamCalls=0,regenCalls=0;
  await page.route('**/api/**',async route=>{
   const req=route.request(),url=new URL(req.url()),p=url.pathname,method=req.method();const data=req.postDataJSON?.bind(req);let status=200,body={};
   if(expired&&p!='/api/user/login'){status=401;body={detail:'Not authenticated'};}
   else if(p==='/api/user/register'){body={userid:10086,message:'注册成功'};}
   else if(p==='/api/user/login')body={access_token:'mobile-test-token'};
   else if(p==='/api/user/me')body={userid:10086};
   else if(p==='/api/conversations'&&method==='GET')body={data:conversations};
   else if(p==='/api/conversations'&&method==='POST'){conversations=[{id:42,title:data().title,created_at:day}];body={data:conversations[0]};}
   else if(p==='/api/conversations/42/messages')body={data:messages};
   else if(p==='/api/conversations/42'&&method==='DELETE'){conversations=[];messages=[];body={};}
   else if(p==='/api/chat/stream'||p==='/api/chat/regenerate'){
    const regenerate=p.endsWith('regenerate');if(regenerate)regenCalls++;else streamCalls++;modeBody=data();if(!regenerate)messages.push({id:messages.length+1,role:'user',content:modeBody.message});
    if(broken){broken=false;return route.abort('connectionreset');}
    messages.push({id:messages.length+1,role:'assistant',content:answer,sources:[source]});
    return route.fulfill({status:200,headers:{'Content-Type':'text/plain; charset=utf-8','X-Knowledge-Sources':Buffer.from(JSON.stringify([source])).toString('base64url')},body:answer});
   }else if(p==='/api/knowledge/documents')body={data:documents};
   else if(p==='/api/knowledge/upload'){documents=[{id:9,filename:'手机测试.txt',file_type:'txt',chunk_count:0,latest_task:{status:'processing',progress:25,stage:'解析中'}}];body={task_id:1,filename:'手机测试.txt',message:'上传成功'};}
   else if(p==='/api/knowledge/tasks/1'){taskReads++;documents[0].chunk_count=2;documents[0].latest_task={status:'completed'};body={status:'completed',progress:100,stage:'已完成'};}
   else if(p==='/api/knowledge/documents/9'&&method==='DELETE'){documents=[];}
   else if(p==='/api/plans'&&method==='GET')body={day,today:day,yesterday:'2026-10-19',tasks,yesterday_completed:[]};
   else if(p==='/api/plans'&&method==='POST'){tasks.push({id:'task-a',...data(),revision:1,completed_at:null});body=tasks[0];status=201;}
   else if(p==='/api/plans/task-a'&&method==='PATCH'){
    if(conflict){status=409;body={detail:'计划已更新'};conflict=false;tasks[0].revision++;}
    else{assert.equal(data().base_revision,tasks[0].revision);tasks[0]={...tasks[0],...data(),revision:tasks[0].revision+1,completed_at:data().completed?day+'T10:00:00+08:00':null};body=tasks[0];}
   }else if(p==='/api/plans/task-a'&&method==='DELETE'){tasks=[];}
   else {status=404;body={detail:`Unexpected test request ${method} ${p}`};}
   await route.fulfill({status,contentType:'application/json',body:JSON.stringify(body)});
  });
  page.on('dialog',d=>d.accept());
  await page.goto('http://127.0.0.1:8006/mobile/');await page.locator('#auth-dialog').waitFor({state:'visible'});
  if(width===430)await page.locator('#auth-toggle').click();
  await page.locator('#auth-user').fill('10086');await page.locator('#auth-password').fill('test-only');await page.locator('#auth-submit').click();await page.locator('#auth-dialog').waitFor({state:'hidden'});
  async function overflow(){assert(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth),`horizontal overflow ${width}`);const wide=await page.locator('.app').evaluate(el=>el.scrollWidth>el.clientWidth);assert(!wide);}
  await overflow();await page.screenshot({path:path.join(output,`chat-${width}.png`)});
  await page.locator('#tools-open').click();await page.locator('#deep-mode').check();await page.locator('#web-mode').check();await page.locator('#tools-dialog [data-close]').click();
  await page.locator('#message-input').fill('请总结我的项目资料');await page.locator('#send').click();await page.waitForFunction(()=>document.querySelector('#send').getAttribute('aria-label')==='发送消息'&&document.querySelectorAll('.message.assistant h2').length>0);
  assert.equal(modeBody.mode,'deep');assert.equal(modeBody.use_web,true);assert.equal(await page.evaluate(()=>window.pwned),undefined);assert.equal(await page.locator('.sources summary').count(),1);await overflow();
  await page.locator('.sources summary').click();await page.screenshot({path:path.join(output,`answer-${width}.png`)});
  broken=true;await page.locator('#message-input').fill('断网后还能恢复吗');await page.locator('#send').click();await page.locator('#chat-recovery').waitFor({state:'visible'});assert.equal(streamCalls,2);await page.locator('#retry-chat').click();await page.waitForFunction(()=>document.querySelector('#chat-recovery').hidden);assert.equal(regenCalls,1);assert.equal(messages.filter(m=>m.role==='user').length,2);
  await page.locator('[data-tab=knowledge]').click();await page.locator('#file-input').setInputFiles({name:'手机测试.txt',mimeType:'text/plain',buffer:Buffer.from('这是一份测试资料')});await page.waitForFunction(()=>document.querySelector('#documents').textContent.includes('已就绪'));assert(taskReads>0);await overflow();await page.screenshot({path:path.join(output,`knowledge-${width}.png`)});
  documents[0].latest_task={status:'failed',error_message:'测试解析失败'};await page.locator('#documents-refresh').click();await page.waitForFunction(()=>document.querySelector('#documents').textContent.includes('测试解析失败'));
  await page.locator('#file-input').setInputFiles({name:'large.pdf',mimeType:'application/pdf',buffer:Buffer.alloc(10*1024*1024+1)});await page.waitForFunction(()=>document.querySelector('#toast').textContent.includes('不能超过'));
  await page.locator('[data-tab=plans]').click();await page.locator('#plan-add').click();await page.locator('#plan-form [name=title]').fill('完成一个能在手机电脑和桌面硬件之间同步的知识库日程任务');await page.locator('#plan-save').click();await page.locator('#plan-dialog').waitFor({state:'hidden'});await page.locator('#plans input[type=checkbox]').check();await page.waitForFunction(()=>document.querySelector('#plans .task.done'));
  conflict=true;await page.locator('#plans input[type=checkbox]').uncheck();await page.waitForFunction(()=>document.querySelector('#toast').textContent.includes('其他设备更新'));assert(await page.locator('#plans input[type=checkbox]').isChecked());await overflow();await page.screenshot({path:path.join(output,`plans-${width}.png`)});
  await page.locator('[data-plan-view=done]').click();assert((await page.locator('#plans').innerText()).includes('昨天没有'));await page.locator('[data-plan-view=day]').click();
  await page.locator('#plans .actions button').first().click();await page.locator('#plan-form [name=title]').fill('修改后的计划');await page.locator('#plan-save').click();await page.locator('#plan-dialog').waitFor({state:'hidden'});assert.equal(tasks[0].title,'修改后的计划');
  await page.locator('#plans .actions button').last().click();await page.waitForFunction(()=>document.querySelector('#plans .empty'));
  await page.locator('[data-tab=knowledge]').click();await page.locator('#documents .delete-button').click();await page.waitForFunction(()=>document.querySelector('#documents .empty'));
  await page.locator('#history-open').click();await page.locator('#history-list .conversation-more summary').click();await page.locator('#history-list .delete-button').click();await page.waitForFunction(()=>document.querySelector('#history-list .empty'));if(await page.locator('#history-dialog').isVisible())await page.locator('#history-dialog [data-close]').click();
  expired=true;await page.locator('[data-tab=knowledge]').click();await page.locator('#auth-dialog').waitFor({state:'visible'});assert((await page.locator('#auth-error').textContent()).includes('登录已过期'));assert.equal(await page.evaluate(()=>localStorage.getItem('zhi_mobile_token')),null);
  assert.deepEqual(errors,[]);results.push({width,passed:true,streamCalls,regenCalls});await context.close();
 }
 fs.writeFileSync(path.join(output,'results.json'),JSON.stringify(results,null,2));console.log(JSON.stringify(results));
 }finally{await browser.close();}
})().catch(e=>{console.error(e);process.exit(1);});
