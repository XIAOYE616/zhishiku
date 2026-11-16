const {chromium}=require(process.env.PLAYWRIGHT_MODULE||'playwright');
const assert=require('node:assert/strict'),fs=require('node:fs');
(async()=>{
 const browser=await chromium.launch({channel:process.env.PLAYWRIGHT_CHANNEL||'chrome',headless:true});
 const context=await browser.newContext({viewport:{width:1440,height:1000}});
 await context.addInitScript(()=>{localStorage.setItem('access_token','test-only');localStorage.setItem('zhi_mobile_token','test-only');});
 let user=10086,failToggle=false,rows=[],sent=[];
 const errors=[],original='项目预算1500元，其中硬件1100元、API费用400元。\n    hardware = 1100\n'+'# 保留完整原文及缩进\n'.repeat(70);
 const source={source_type:'memory',filename:'记忆 #7',memory_id:7,content_hash:'hash7',excerpt:'项目预算1500元',loaded:true};
 await context.route('**/api/**',async route=>{
  const req=route.request(),p=new URL(req.url()).pathname;let data={data:[]};
  if(p==='/api/user/me')data={userid:user};
  else if(p==='/api/conversations'&&req.method()==='GET')data={data:[{id:1,title:'记忆增强验证'}]};
  else if(p==='/api/conversations'&&req.method()==='POST')data={data:{id:1,title:'记忆增强验证'}};
  else if(p.endsWith('/messages'))data={data:rows};
  else if(p==='/api/memory/enhancement'){
   if(failToggle)return route.fulfill({status:503,contentType:'application/json',body:JSON.stringify({detail:'索引服务暂不可用，请稍后重试'})});
   data={records:1};
  } else if(p==='/api/memory/7')data={data:{id:7,content:original,content_hash:'hash7',protected:true,active:true}};
  else if(p==='/api/memory/7/replace')data={data:{id:8,content:req.postDataJSON().content,content_hash:'hash8',active:true}};
  else if(p==='/api/chat/stream'||p==='/api/chat/regenerate'){
   const body=req.postDataJSON();sent.push(body);const sources=body.memory_enhanced?[source]:[];
   rows.push({id:rows.length+1,role:'user',content:body.message||'重新生成'});
   rows.push({id:rows.length+1,role:'assistant',content:'硬件预算是1100元。',sources});
   return route.fulfill({contentType:'text/plain; charset=utf-8',body:'硬件预算是1100元。',headers:{'X-Knowledge-Sources':Buffer.from(JSON.stringify(sources)).toString('base64url'),'X-Memory-Status':body.memory_enhanced?'ready':'off'}});
  } else if(p==='/api/plans')data={day:'2026-11-16',today:'2026-11-16',yesterday:'2026-11-15',tasks:[],yesterday_completed:[]};
  await route.fulfill({contentType:'application/json',body:JSON.stringify(data)});
 });
 const page=await context.newPage();page.on('pageerror',e=>errors.push(e.message));
 async function ready(){await page.waitForFunction(()=>document.querySelector('#user-name')?.textContent.includes(String(window.currentWorkspaceUser))&&window.currentWorkspaceUser);await page.locator('#splash-screen').waitFor({state:'detached'});}
 async function send(text){const response=page.waitForResponse(r=>new URL(r.url()).pathname==='/api/chat/stream');await page.locator('#message-input').fill(text);await page.locator('.send-button').click();await response;await page.waitForFunction(()=>!window.ZhiApp.sending);}
 try{
  await page.goto('http://127.0.0.1:8002/');await ready();
  assert.equal(await page.locator('#memory-enhanced-button').getAttribute('aria-pressed'),'false');
  await send('默认模式回答');assert.equal(sent.at(-1).memory_enhanced,false);
  await page.locator('#composer-tools-toggle').click();await page.locator('#memory-enhanced-button').click();
  await page.waitForFunction(()=>document.querySelector('#memory-enhanced-button').getAttribute('aria-pressed')==='true');
  await page.locator('#composer-tools-toggle').click();await send('我的硬件预算是多少？');assert.equal(sent.at(-1).memory_enhanced,true);
  await page.locator('.knowledge-sources').last().locator('summary').click();
  await page.locator('.knowledge-source-title').last().click();
  await page.locator('#note-dialog').waitFor({state:'visible'});
  assert.equal(await page.locator('#note-dialog .memory-original').textContent(),original);
  await page.screenshot({path:'logs/memory-enhancement-original.png',fullPage:true});
  await page.getByRole('button',{name:'更新为新版本'}).click();
  await page.locator('#note-dialog textarea').fill('新版预算1500元，精确内容保留');
  await page.getByRole('button',{name:'保存新版本'}).click();
  await page.locator('#note-dialog').waitFor({state:'hidden'});
  await page.screenshot({path:'logs/memory-enhancement-desktop.png',fullPage:true});
  await page.reload();await ready();assert.equal(await page.locator('#memory-enhanced-button').getAttribute('aria-pressed'),'true');
  user=20000;await page.reload();await ready();assert.equal(await page.locator('#memory-enhanced-button').getAttribute('aria-pressed'),'false');
  user=10086;await page.reload();await ready();assert.equal(await page.locator('#memory-enhanced-button').getAttribute('aria-pressed'),'true');
  await page.locator('#composer-mode-chips').getByRole('button',{name:'记忆增强 ×'}).click();
  await page.waitForFunction(()=>document.querySelector('#memory-enhanced-button').getAttribute('aria-pressed')==='false');
  await send('回到速度优先');assert.equal(sent.at(-1).memory_enhanced,false);
  failToggle=true;await page.locator('#composer-tools-toggle').click();await page.locator('#memory-enhanced-button').click();
  await page.waitForFunction(()=>document.querySelector('#toast').textContent.includes('索引服务暂不可用'));
  assert.equal(await page.locator('#memory-enhanced-button').getAttribute('aria-pressed'),'false');assert.equal(await page.locator('#memory-enhanced-button').isEnabled(),true);
  failToggle=false;await page.setViewportSize({width:390,height:844});
  await page.waitForTimeout(400);
  await page.locator('#memory-enhanced-button').click();
  await page.waitForFunction(()=>document.querySelector('#memory-enhanced-button').getAttribute('aria-pressed')==='true');
  assert(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth));
  await page.screenshot({path:'logs/memory-enhancement-narrow.png',fullPage:true});
  const mobile=await context.newPage();mobile.on('pageerror',e=>errors.push(e.message));await mobile.setViewportSize({width:390,height:844});
  await mobile.goto('http://127.0.0.1:8002/mobile/');await mobile.waitForFunction(()=>!document.querySelector('#auth-dialog').open);
  await mobile.locator('#tools-open').click();assert.equal(await mobile.locator('#memory-mode').isChecked(),true);
  await mobile.locator('#memory-mode').uncheck();await mobile.waitForFunction(()=>!document.querySelector('#memory-mode').disabled);
  await mobile.locator('#memory-mode').check();await mobile.waitForFunction(()=>!document.querySelector('#memory-mode').disabled);
  assert.equal(await mobile.evaluate(()=>localStorage.getItem('zhi:memory-enhanced:10086')),'true');
  await mobile.screenshot({path:'logs/memory-enhancement-mobile.png',fullPage:true});
  await mobile.locator('#tools-dialog [data-close]').click();
  await mobile.locator('#message-input').fill('查看预算');await mobile.locator('#send').click();
  await mobile.waitForFunction(()=>document.querySelector('#messages').textContent.includes('1100'));
  assert.equal(sent.at(-1).memory_enhanced,true);
  assert(await mobile.evaluate(()=>document.documentElement.scrollWidth<=innerWidth));
  assert.deepEqual(errors,[]);
  fs.writeFileSync('logs/memory-browser-verification.json',JSON.stringify({desktop:true,mobile:true,narrow_width:390,default_off:true,per_account:true,persisted:true,request_flag:true,full_original_viewer:true,failure_retry:true,cloud_calls:0,api:'mocked',errors},null,2));
  console.log('MEMORY_BROWSER_OK');
 }finally{await browser.close();}
})().catch(e=>{console.error(e);process.exit(1);});
