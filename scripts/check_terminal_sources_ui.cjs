// Verify the actual web citation panel understands terminal web sources.
const {chromium}=require('playwright');
const assert=require('assert/strict');
(async()=>{
  const browser=await chromium.launch({channel:'msedge',headless:true});
  try{
    const context=await browser.newContext();
    await context.addInitScript(token=>localStorage.setItem('access_token',token),process.env.ZHI_TEST_TOKEN);
    await context.route('https://example.com/terminal-source',route=>route.fulfill({contentType:'text/html',body:'<title>Source test</title>'}));
    const page=await context.newPage();
    const errors=[];page.on('pageerror',e=>errors.push(e.message));
    await page.goto('http://127.0.0.1:8002/');
    await page.waitForFunction(()=>document.querySelector('#user-name')?.textContent.includes('10086'));
    await page.evaluate(()=>window.dispatchEvent(new CustomEvent('workspace-sources',{detail:{sources:[{
      source_type:'web',filename:'终端网页引用验收',url:'https://example.com/terminal-source',excerpt:'测试资料，不是实际新闻。',published_date:'2026-10-16',retrieved_at:'2026-10-16T18:00:00+08:00'
    }]}})));
    const card=page.locator('.reference-card').filter({hasText:'终端网页引用验收'});
    await card.waitFor({state:'visible'});
    assert((await card.textContent()).includes('发布时间：2026-10-16'));
    const popupPromise=page.waitForEvent('popup');
    await card.getByRole('button',{name:'打开网页',exact:true}).click();
    const popup=await popupPromise;await popup.waitForLoadState();
    assert.equal(popup.url(),'https://example.com/terminal-source');
    assert.deepEqual(errors,[]);
    console.log('WEB_SOURCE_PANEL_DATE_AND_LINK_OK');
  }finally{await browser.close();}
})().catch(error=>{console.error(error);process.exitCode=1;});
