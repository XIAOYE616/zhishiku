const {chromium}=require('playwright');const assert=require('node:assert/strict');const fs=require('node:fs');
(async()=>{
 const browser=await chromium.launch({channel:'msedge',headless:true,args:['--use-fake-ui-for-media-stream','--use-fake-device-for-media-stream']});
 const context=await browser.newContext({viewport:{width:1440,height:1000},permissions:['microphone']});
 await context.addInitScript(()=>{localStorage.setItem('access_token','test-only');localStorage.setItem('zhi_mobile_token','test-only');});
 let conversations=[{id:1,title:'项目规划讨论',created_at:new Date().toISOString(),updated_at:new Date().toISOString()},{id:2,title:'另一段对话',created_at:'2026-01-01',updated_at:'2026-01-01'}],calls=0,rows=[{id:1,role:'user',content:'我正在开发知识库。'},{id:2,role:'assistant',content:'好的，我们继续讨论这个项目。'}];
 const page=await context.newPage(),errors=[],requests=[];page.on('pageerror',e=>errors.push(e.message));
 await context.route('**/api/**',async route=>{
  const req=route.request(),url=new URL(req.url()),p=url.pathname;requests.push(p);let data={};
  if(p==='/api/user/me')data={userid:10086};
  else if(p==='/api/conversations'&&req.method()==='GET')data={data:conversations};
  else if(p==='/api/conversations'&&req.method()==='POST'){data={data:{id:3,title:'新对话'}};conversations.unshift({...data.data,created_at:new Date().toISOString(),updated_at:new Date().toISOString()});}
  else if(p.endsWith('/messages'))data={data:rows};
  else if(p==='/api/knowledge/documents'||p==='/api/pages/tree')data={data:[]};
  else if(p==='/api/speech/transcribe')data={text:'这是通过语音识别填写的文字'};
  else if(p==='/api/conversations/1'&&req.method()==='PATCH'){conversations[0].title=req.postDataJSON().title;data={data:conversations[0]};}
  else if(p==='/api/chat/stream'){calls++;const body=req.postDataJSON();assert.equal(body.knowledge_mode,'off');rows=[...rows,{id:3,role:'user',content:body.message},{id:4,role:'assistant',content:'这是基于上文继续的回答。'}];return route.fulfill({contentType:'text/plain',body:'这是基于上文继续的回答。'});}
  else if(p==='/api/plans')data={day:'2026-10-20',today:'2026-10-20',yesterday:'2026-10-19',tasks:[],yesterday_completed:[]};
  else return route.fulfill({status:404,contentType:'application/json',body:'{"detail":"test endpoint unavailable"}'});
  await route.fulfill({contentType:'application/json',body:JSON.stringify(data)});
 });
 try{
  await page.goto('http://127.0.0.1:8002/');await page.waitForFunction(()=>document.querySelector('#user-name')?.textContent.includes('10086'));
  await page.locator('.history-item[data-conversation-id="1"]').click();await page.waitForFunction(()=>document.querySelector('#messages').textContent.includes('开发知识库'));
  assert.equal(await page.locator('#agent-panel,#digital-persona-modal,#agent-mode-button').count(),0);
  await page.locator('#conversation-search').fill('另一段');assert.equal(await page.locator('.history-item').count(),1);await page.locator('#conversation-search').fill('');
  page.once('dialog',d=>d.accept('已整理的项目会话'));await page.locator('.history-row').first().locator('summary').click();await page.locator('.history-row').first().getByRole('button',{name:'重命名',exact:true}).click();await page.waitForFunction(()=>document.querySelector('#conversation-title').textContent==='已整理的项目会话');
  await page.locator('#message-input').fill('会话一的草稿');await page.locator('.history-item[data-conversation-id="2"]').click();await page.waitForTimeout(100);assert.equal(await page.locator('#message-input').inputValue(),'');await page.locator('#message-input').fill('会话二的草稿');await page.locator('.history-item[data-conversation-id="1"]').click();await page.waitForTimeout(100);assert.equal(await page.locator('#message-input').inputValue(),'会话一的草稿');
  await page.locator('#message-input').fill('');await page.locator('#voice-input-button').click();await page.waitForFunction(()=>document.querySelector('#voice-input-button').classList.contains('recording'));await page.waitForTimeout(600);await page.locator('#voice-input-button').click();await page.waitForFunction(()=>document.querySelector('#message-input').value.includes('语音识别'));assert.equal(calls,0);
  await page.locator('#knowledge-mode').selectOption('off');await page.locator('.send-button').click();await page.waitForFunction(()=>document.querySelector('#messages').textContent.includes('这是基于上文继续的回答。'));assert.equal(calls,1);
  await page.screenshot({path:'logs/upgrade-desktop.png',fullPage:true});assert.deepEqual(errors,[]);assert(!requests.some(p=>p.includes('/agent')||p.includes('persona')));
  // Real HTTPS certificate validation, without ignoreHTTPSErrors.
  const secure=await context.newPage();await secure.setViewportSize({width:390,height:844});await secure.goto('https://127.0.0.1:8443/mobile/');assert(await secure.evaluate(()=>isSecureContext));await secure.locator('#auth-dialog').waitFor({state:'hidden'});
  await secure.locator('#mobile-voice').click();await secure.waitForFunction(()=>document.querySelector('#mobile-voice').classList.contains('recording'));await secure.waitForTimeout(600);await secure.locator('#mobile-voice').click();await secure.waitForFunction(()=>document.querySelector('#message-input').value.includes('语音识别'));assert.equal(calls,1);await secure.waitForTimeout(250);await secure.screenshot({path:'logs/upgrade-mobile.png',fullPage:true});
  fs.writeFileSync('logs/upgrade-browser-results.json',JSON.stringify({desktop:true,voice_fill_without_send:true,drafts_isolated:true,rename_search:true,https_trusted:true,errors},null,2));console.log('DESKTOP_VOICE_DRAFTS_RENAME_HTTPS_OK');
 }finally{await browser.close();}
})().catch(e=>{console.error(e);process.exit(1);});
