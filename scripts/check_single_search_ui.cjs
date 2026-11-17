// Replay the verified public news answer; no extra search, model call or database writes.
const modulePath=process.env.PLAYWRIGHT_MODULE;
if(!modulePath)throw new Error('请先设置 PLAYWRIGHT_MODULE，指向 playwright-core 所在目录');
const {chromium}=require(modulePath);
const fs=require('node:fs'),assert=require('node:assert/strict');
(async()=>{
 const report=JSON.parse(fs.readFileSync('logs/single-search-live-verification.json','utf8'));
 const {answer,sources}=report.requests[0], errors=[];let rows=[];
 const browser=await chromium.launch({channel:'chrome',headless:true});
 try{
  const context=await browser.newContext({viewport:{width:1440,height:960},reducedMotion:'reduce'});
  await context.addInitScript(()=>localStorage.setItem('access_token','mocked-ui-only'));
  await context.route('**/api/**',async route=>{
   const req=route.request(),p=new URL(req.url()).pathname;let data={data:[]};
   if(p==='/api/user/me')data={userid:1001};
   else if(p==='/api/conversations'&&req.method()==='POST')data={data:{id:1,title:'科技新闻界面验证'}};
   else if(p==='/api/conversations')data={data:[{id:1,title:'科技新闻界面验证'}]};
   else if(p.endsWith('/messages'))data={data:rows};
   else if(p==='/api/chat/stream'){
    rows=[{id:1,role:'user',content:report.question},{id:2,role:'assistant',content:answer,sources}];
    return route.fulfill({status:200,contentType:'text/plain',headers:{'X-Response-Route':'normal','X-Fast-Reply':'0','X-Web-Search-Policy':'single',
       'X-Knowledge-Sources':Buffer.from(JSON.stringify(sources)).toString('base64')},body:answer});
   }
   await route.fulfill({contentType:'application/json',body:JSON.stringify(data)});
  });
  const page=await context.newPage();page.on('pageerror',e=>errors.push(e.message));
  await page.goto('http://127.0.0.1:8002/');await page.locator('#splash-screen').waitFor({state:'detached'});
  await page.locator('#message-input').fill(report.question);await page.locator('.send-button').click();
  await page.locator('.message.assistant').waitFor();await page.waitForFunction(()=>!window.ZhiApp.sending);
  const bubble=page.locator('.message.assistant .bubble');
  assert(/今日.*新闻/.test(await bubble.textContent()));assert((await bubble.locator('h1,h2,h3').first().textContent()).includes('新闻'));
  await page.screenshot({path:'logs/single-search-desktop.png'});
  await page.locator('.knowledge-sources summary').click();await page.locator('.citation-open').click();
  await page.locator('#reference-panel').waitFor({state:'visible'});await page.keyboard.press('Escape');
  await page.setViewportSize({width:390,height:844});
  assert(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth));
  await page.screenshot({path:'logs/single-search-mobile.png'});assert.deepEqual(errors,[]);
  fs.writeFileSync('logs/single-search-browser.json',JSON.stringify({api:'replayed verified public answer',desktop:true,narrow_width:390,
     chinese_answer:true,source_drawer:true,search_policy:'single',additional_paid_calls:0,errors},null,2));
  console.log('SINGLE_SEARCH_UI_OK');
 }finally{await browser.close();}
})().catch(error=>{console.error(error);process.exit(1)});
