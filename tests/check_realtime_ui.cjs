const {chromium}=require(process.env.PLAYWRIGHT_MODULE||'playwright');
const assert=require('node:assert/strict'),fs=require('node:fs');
(async()=>{
 const token=process.env.REALTIME_TEST_TOKEN;if(!token)throw Error('Run through verify_realtime_live.py --browser');
 const browser=await chromium.launch({channel:'chrome',headless:true});
 const context=await browser.newContext({viewport:{width:1440,height:1000}});
 await context.addInitScript(value=>localStorage.setItem('access_token',value),token);
 const page=await context.newPage(),errors=[];page.on('pageerror',e=>errors.push(e.message));
 try{
  await page.goto('http://127.0.0.1:8002/');await page.locator('#splash-screen').waitFor({state:'detached'});
  async function ask(text){const response=page.waitForResponse(r=>new URL(r.url()).pathname==='/api/chat/stream');await page.locator('#message-input').fill(text);await page.locator('.send-button').click();await response;await page.waitForFunction(()=>!window.ZhiApp.sending);}
  await ask('现在几点');await page.getByText('本地时间',{exact:true}).last().waitFor();
  await page.locator('#composer-tools-toggle').click();await page.locator('#web-search-button').click();await page.locator('#composer-tools-toggle').click();
  await ask('长春明天天气怎么样');await page.getByText('天气快查',{exact:true}).last().waitFor();
  assert((await page.locator('#messages').textContent()).includes('尚未配置'));
  const conversationId=await page.locator('.history-item.active').getAttribute('data-conversation-id');
  await page.screenshot({path:'logs/realtime-desktop.png'});
  await page.setViewportSize({width:390,height:844});await page.waitForTimeout(350);assert(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth));
  assert(await page.locator('.sidebar').evaluate(el=>el.getBoundingClientRect().right<=0));
  await page.screenshot({path:'logs/realtime-narrow.png'});await page.reload();await page.locator('#splash-screen').waitFor({state:'detached'});
  await page.setViewportSize({width:1440,height:1000});await page.locator(`.history-item[data-conversation-id="${conversationId}"]`).click();
  await page.waitForFunction(()=>document.querySelector('#messages').textContent.includes('尚未配置'));assert.deepEqual(errors,[]);
  fs.writeFileSync('logs/realtime-browser-verification.json',JSON.stringify({api:'real_local',desktop:true,narrow_width:390,fast_route_badges:true,refresh_history:true,errors},null,2));
  console.log('REALTIME_BROWSER_OK');
 }finally{await browser.close();}
})().catch(error=>{console.error(error);process.exit(1)});
