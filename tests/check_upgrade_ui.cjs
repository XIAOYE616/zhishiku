const {chromium}=require(process.env.PLAYWRIGHT_MODULE||'playwright');
const assert=require('node:assert/strict'),fs=require('node:fs');
(async()=>{
 const browser=await chromium.launch({channel:'chrome',headless:true});
 const context=await browser.newContext({viewport:{width:1440,height:1000}});
 await context.addInitScript(()=>localStorage.setItem('access_token','test-only'));
 let state='processing',fail=false,requests=[],job={id:11,document_id:1,kind:'summary',stage:'summary_level_0',progress:45,status:'processing'};
 const errors=[];
 await context.route('**/api/**',async route=>{
  const req=route.request(),path=new URL(req.url()).pathname;requests.push({path,method:req.method()});let result={data:[]};
  if(path==='/api/user/me')result={userid:10086};
  else if(path==='/api/knowledge/capabilities')result={max_upload_bytes:52428800};
  else if(path==='/api/knowledge/documents')result={data:[{id:1,filename:'演示资料.txt',file_type:'txt',created_at:'2026-11-16T10:00:00',chunk_count:20,status:'completed'}]};
  else if(path==='/api/document-jobs/estimate/1')result={filename:'演示资料.txt',source_chunks:20,initial_calls:3,notice:'模拟云调用确认'};
  else if(path==='/api/document-jobs'&&req.method()==='POST'){job={...job,status:'processing',kind:req.postDataJSON().kind};result={data:job};}
  else if(path==='/api/document-jobs')result={data:[job]};
  else if(path==='/api/document-jobs/11/cancel'){state='cancelled';result={data:{...job,status:state}};}
  else if(path==='/api/document-jobs/11/retry'){state='completed';result={data:{...job,status:state}};}
  else if(path==='/api/document-jobs/11'){
   if(fail){fail=false;return route.fulfill({status:503,contentType:'application/json',body:JSON.stringify({detail:'队列服务暂不可用'})});}
   result={data:{...job,status:state,progress:state==='completed'?100:45,error_message:state==='needs_attention'?'上次调用结果未知':null,result:state==='completed'?{text:'全文总结：预算1500元，来源片段#1。'}:null}};
  } else if(path==='/api/knowledge/documents/1/processing')result={data:{id:3,task_id:3,status:'failed',stage:'failed',progress:0,error_message:'原文件保留，请重试'}};
  else if(path==='/api/knowledge/documents/1/reindex')result={data:{id:3,status:'queued',progress:0}};
  else if(path==='/api/knowledge/tasks/3')result={task_id:3,status:'completed',stage:'completed',progress:100};
  else if(path==='/api/knowledge/tasks/3/retry')result={data:{id:3,status:'queued'}};
  else if(path==='/api/plans')result={day:'2026-11-16',today:'2026-11-16',yesterday:'2026-11-15',tasks:[],yesterday_completed:[]};
  await route.fulfill({contentType:'application/json',body:JSON.stringify(result)});
 });
 const page=await context.newPage();page.on('pageerror',e=>errors.push(e.message));
 let confirmations=0;page.on('dialog',async d=>{confirmations++;await d.accept();});
 const dialog=page.getByRole('dialog',{name:'资料任务'});
 try{
  await page.goto('http://127.0.0.1:8002/');await page.locator('#splash-screen').waitFor({state:'detached'});
  await page.locator('#library-nav').click();await page.locator('.document-operations summary').click();
  await page.getByRole('button',{name:'全文总结',exact:true}).click();await dialog.waitFor({state:'visible'});
  assert.equal(confirmations,1);assert.equal(requests.filter(r=>r.method==='POST'&&r.path==='/api/document-jobs').length,1);
  await dialog.getByRole('button',{name:'停止后续处理'}).click();await page.waitForFunction(()=>document.querySelector('dialog[aria-label="资料任务"] [data-status="cancelled"]'));
  state='completed';await dialog.getByRole('button',{name:'关闭',exact:true}).click();
  await page.getByRole('button',{name:'任务与结果'}).click();await page.waitForTimeout(1650);
  await page.waitForFunction(()=>[...document.querySelectorAll('dialog')].some(d=>d.open&&d.textContent.includes('预算1500元')));
  await dialog.getByRole('button',{name:'下载结果'}).waitFor();await page.screenshot({path:'logs/upgrade-summary-desktop.png'});
  await page.keyboard.press('Escape');
  await page.getByRole('button',{name:'处理状态',exact:true}).click();await dialog.getByRole('button',{name:'重试',exact:true}).click();
  await page.waitForFunction(()=>document.querySelector('dialog[aria-label="资料任务"] [data-status="completed"]'));await page.keyboard.press('Escape');
  const count=requests.filter(r=>r.method==='POST'&&r.path==='/api/document-jobs').length;
  await page.reload();await page.locator('#splash-screen').waitFor({state:'detached'});await page.locator('#library-nav').click();
  assert.equal(requests.filter(r=>r.method==='POST'&&r.path==='/api/document-jobs').length,count);
  await page.setViewportSize({width:390,height:844});await page.locator('.document-operations summary').click();
  await page.getByRole('button',{name:'任务与结果'}).click();
  await page.waitForFunction(()=>[...document.querySelectorAll('dialog')].some(d=>d.open&&d.textContent.includes('预算1500元')));
  assert(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth));await page.screenshot({path:'logs/upgrade-summary-narrow.png'});await page.keyboard.press('Escape');
  state='needs_attention';await page.getByRole('button',{name:'任务与结果'}).click();await page.waitForTimeout(1650);await dialog.getByRole('button',{name:'重试',exact:true}).click();
  assert.equal(confirmations,2);await page.waitForFunction(()=>[...document.querySelectorAll('dialog')].some(d=>d.open&&d.textContent.includes('预算1500元')));await page.keyboard.press('Escape');
  state='processing';fail=true;await page.getByRole('button',{name:'任务与结果'}).click();await dialog.getByRole('button',{name:'重新读取'}).waitFor();
  await dialog.getByRole('button',{name:'重新读取'}).click();await dialog.getByRole('button',{name:'停止后续处理'}).waitFor();
  await page.keyboard.press('Escape');assert.deepEqual(errors,[]);
  fs.writeFileSync('logs/upgrade-browser-verification.json',JSON.stringify({desktop:true,narrow_width:390,explicit_confirmation:true,cancel_retry:true,unknown_requires_confirmation:true,refresh_no_resubmit:true,error_retry:true,cloud_calls:0,api:'mocked',errors},null,2));
  console.log('UPGRADE_BROWSER_OK');
 }finally{await browser.close();}
})().catch(e=>{console.error(e);process.exit(1)});
