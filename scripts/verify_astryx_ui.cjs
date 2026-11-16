const {chromium} = require(process.env.PLAYWRIGHT_MODULE || 'D:/AI/直播切片agent/frontend/node_modules/playwright-core');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const base = process.env.UI_BASE_URL || 'http://127.0.0.1:8002';
const output = path.resolve('logs/astryx-ui-20261116');
fs.mkdirSync(output, {recursive:true});
const checks = [], errors = [], writes = [];
const snapshot = {id:'demo-note', title:'项目灵感 · 演示笔记', parent_id:null, sort_order:0, is_favorite:true, revision:1,
  body_json:{type:'doc',content:[{type:'heading',attrs:{level:2,blockId:'block-1'},content:[{type:'text',text:'让资料成为下一次思考的起点'}]},
    {type:'paragraph',attrs:{blockId:'block-2'},content:[{type:'text',text:'这是一篇界面验证用的笔记，不会写入真实数据库。'}]}]}, index:{status:'ready'}};
let saved = structuredClone(snapshot), failDocuments = false, failSearch = false, expired = false;
const docs = [{id:1,filename:'产品设计资料.pdf',file_type:'pdf',status:'completed',chunk_count:12,created_at:'2026-11-16T08:00:00'},
  {id:2,filename:'学习笔记.txt',file_type:'txt',status:'completed',chunk_count:4,created_at:'2026-11-16T09:00:00'}];
const messages = [{id:1,role:'user',content:'这份资料的重点是什么？'},
  {id:2,role:'assistant',content:'## 资料重点\n\n结合**来源**核对信息，保存自己的思考。\n\n- 整理资料\n- 持续积累',sources:[{source_type:'file',document_id:1,filename:'产品设计资料.pdf',excerpt:'演示资料中的来源摘录。',chunk_id:1}]}];
async function fixtures(context) {
  await context.route('**/api/**', async route => {
    const req = route.request(), url = new URL(req.url()), p = url.pathname, method = req.method();
    if (method !== 'GET') writes.push({path:p,method});
    const json = (data,status=200,headers={}) => route.fulfill({status,contentType:'application/json',headers,body:JSON.stringify(data)});
    if (expired) return json({detail:'登录已过期，请重新登录'},401);
    if (p === '/api/user/me') return json({userid:1001});
    if (p === '/api/knowledge/capabilities') return json({max_upload_bytes:52428800});
    if (p === '/api/conversations' && method === 'GET') return json({data:[{id:1,title:'资料问答 · 演示',updated_at:'2026-11-16T10:00:00'}]});
    if (p === '/api/conversations' && method === 'POST') return json({data:{id:3,title:'新的演示对话'}});
    if (p.endsWith('/messages')) return json({data:messages});
    if (p === '/api/pages/tree') return json({data:[saved]});
    if (p === '/api/pages/demo-note' && method === 'GET') return json({data:saved});
    if (p === '/api/pages/demo-note' && method === 'PUT') {
      const body = req.postDataJSON();
      assert.equal(body.base_revision,saved.revision);
      saved = {...saved,...body,revision:saved.revision+1};
      return json({data:saved});
    }
    if (p === '/api/pages/demo-note' && method === 'PATCH') { saved = {...saved,...req.postDataJSON()}; return json({data:saved}); }
    if (p === '/api/pages/demo-note/versions') return json({data:[{id:1,revision:1,title:snapshot.title,created_at:'2026-11-16T08:00:00'}],next_offset:null});
    if (p === '/api/pages/demo-note/versions/1') return json({data:{...snapshot,body_text:'历史版本：原来的项目灵感。'}});
    if (p === '/api/knowledge/documents') return failDocuments ? json({detail:'资料服务暂不可用，请重试'},503) : json({data:docs});
    if (p === '/api/knowledge/upload') return json({document_id:3,task_id:20,filename:'界面上传验证.txt',status:'queued'});
    if (p === '/api/knowledge/tasks/20') return json({task_id:20,status:'completed',progress:100,stage:'completed'});
    if (p === '/api/workspace/search') return failSearch ? json({detail:'搜索服务暂不可用，请稍后重试'},503)
      : json({data:[{source_type:'page',page_id:'demo-note',block_id:'block-2',title:saved.title,excerpt:'属于自己的思考和资料。'}],next_offset:null});
    if (p === '/api/pages/archived') return json({data:[]});
    if (p === '/api/plans') return json({day:'2026-11-16',today:'2026-11-16',yesterday:'2026-11-15',tasks:[],yesterday_completed:[]});
    if (p === '/api/chat/stream') return route.fulfill({status:200,contentType:'text/plain',headers:{'X-Conversation-Id':'3'},body:'这是一段中文流式界面验证回答。'});
    return json({data:[],next_offset:null});
  });
}
async function shot(page,name) { await page.screenshot({path:path.join(output,`${name}.png`)}); }
async function noOverflow(page,label) {
  const box = await page.evaluate(() => ({document:document.documentElement.scrollWidth,width:innerWidth,input:document.querySelector('#composer').getBoundingClientRect().toJSON(),height:innerHeight}));
  assert(box.document <= box.width,`${label}: horizontal overflow`);
  if (await page.locator('#chat-view').isVisible()) assert(box.input.bottom <= box.height+1,`${label}: composer bottom outside viewport`);
}
function record(name) { checks.push(name); console.log(`PASS ${name}`); }
(async () => {
  const browser = await chromium.launch({channel:'chrome',headless:true});
  try {
    const publicContext = await browser.newContext({viewport:{width:1440,height:960},reducedMotion:'reduce'});
    const guest = await publicContext.newPage(); guest.on('pageerror',e => errors.push(e.message));
    await guest.goto(base); await guest.locator('#splash-screen').waitFor({state:'detached'});
    await guest.locator('#sidebar-toggle').click();
    assert(await guest.locator('body').evaluate(e=>e.classList.contains('sidebar-collapsed')));
    assert(await guest.locator('.sidebar').evaluate(e=>e.inert));
    await guest.reload(); await guest.locator('#splash-screen').waitFor({state:'detached'});
    assert(await guest.locator('body').evaluate(e=>e.classList.contains('sidebar-collapsed')));
    record('desktop sidebar collapse, keyboard isolation and refresh persistence');
    await guest.locator('#topbar-search').click(); await guest.locator('#login-userid').waitFor({state:'visible'});
    assert(await guest.locator('.app').evaluate(e=>e.inert));
    await guest.locator('#auth-toggle').focus(); await guest.keyboard.press('Tab');
    assert(await guest.locator('#auth-close').evaluate(e=>e===document.activeElement));
    await guest.keyboard.press('Escape'); assert(await guest.locator('#auth-modal').isHidden());
    assert(!(await guest.locator('.app').evaluate(e=>e.inert)));
    record('login dialog focus containment, Escape and return to guest browsing');
    await guest.locator('#sidebar-toggle').click(); await noOverflow(guest,'guest desktop'); await shot(guest,'01-desktop-home');
    await publicContext.close();

    const context = await browser.newContext({viewport:{width:1440,height:960},reducedMotion:'reduce'});
    await context.addInitScript(()=>localStorage.setItem('access_token','ui-mocked-token'));
    await fixtures(context);
    const page = await context.newPage(); page.on('pageerror',e=>errors.push(e.message));
    await page.goto(base); await page.locator('#splash-screen').waitFor({state:'detached'});
    await page.locator('#page-tree .page-open').waitFor();
    await page.locator('.welcome-prompt').first().click();
    assert.equal(await page.locator('#message-input').inputValue(),'帮我总结已上传的知识库资料');
    assert.equal(writes.length,0); record('suggestion cards populate input without submitting or charging');
    await page.locator('#message-input').fill('');
    await page.locator('#mobile-tools-button').click();
    assert(await page.locator('.chat-shell').evaluate(e=>e.inert));
    await page.locator('#workspace-close-button').focus(); await page.keyboard.press('Shift+Tab');
    assert(await page.locator('#workspace-panel').evaluate(e=>e.contains(document.activeElement)));
    await shot(page,'02-tools-drawer'); await page.keyboard.press('Escape');
    assert(await page.locator('#mobile-tools-button').evaluate(e=>e===document.activeElement));
    record('tool drawer focus containment, Escape, inert background and focus restoration');
    await page.locator('#composer-tools-toggle').click();
    await page.locator('#composer-tools-menu #web-search-button').waitFor({state:'visible'});
    await page.locator('#web-search-button').click();
    assert.equal(await page.locator('#web-search-button').getAttribute('aria-pressed'),'true');
    await page.keyboard.press('Escape');
    record('web search and input tool menu remain reachable');

    await page.locator('#sidebar-toggle').click();
    await page.locator('#topbar-search').click(); await page.locator('#global-search-input').waitFor({state:'visible'});
    await page.locator('#global-search-input').fill('思考');
    await page.locator('.search-result').first().waitFor(); await shot(page,'03-search');
    await page.keyboard.press('Escape');
    await page.waitForFunction(()=>document.activeElement===document.querySelector('#topbar-search'));
    assert(await page.locator('#topbar-search').evaluate(e=>e===document.activeElement));
    await page.locator('#sidebar-toggle').click(); record('global search when sidebar collapsed, source results and focus restoration');
    await page.locator('#library-nav').click(); await page.locator('.knowledge-document').first().waitFor();
    assert.equal(await page.locator('.knowledge-document').count(),2);
    await noOverflow(page,'library desktop'); await shot(page,'04-library');
    await page.locator('#knowledge-type-filter').selectOption('pdf');
    assert.equal(await page.locator('.knowledge-document').count(),1);
    await page.locator('#knowledge-search-input').fill('不存在的资料');
    await page.locator('.knowledge-empty').filter({hasText:'没有符合'}).waitFor();
    await page.locator('#knowledge-search-input').fill(''); await page.locator('#knowledge-type-filter').selectOption('all');
    record('knowledge cards, combined filters and real empty-state branch');
    await page.locator('#knowledge-file-input').setInputFiles({name:'界面上传验证.txt',mimeType:'text/plain',buffer:Buffer.from('界面模拟上传')});
    await page.waitForFunction(()=>document.querySelector('#knowledge-task-stage').textContent==='处理完成');
    assert(writes.some(r=>r.path==='/api/knowledge/upload'));
    record('upload controls and processing progress using mocked API, no real data changes');

    await page.locator('#page-tree .page-open').click(); await page.locator('.tiptap').waitFor();
    await page.locator('#note-title').fill('灵感笔记 · 自动保存验证');
    await page.waitForFunction(()=>document.querySelector('#note-save-status').textContent==='已保存');
    assert.equal(saved.title,'灵感笔记 · 自动保存验证'); assert.equal(saved.revision,2);
    await page.locator('.tiptap').click(); await page.keyboard.press('Control+End'); await page.keyboard.type(' 继续记录新的思考。');
    await page.waitForTimeout(1100); assert(saved.revision>=3);
    await shot(page,'05-note-editor');
    await page.locator('#return-chat').click(); await page.locator('#page-tree .page-open').click();
    assert((await page.locator('.tiptap').textContent()).includes('继续记录新的思考'));
    record('Tiptap Chinese input, autosave revision and page-switch persistence');

    await page.locator('#return-chat').click();
    await page.locator('#history-list .history-item').first().click();
    await page.locator('.message.assistant').waitFor(); await shot(page,'06-chat-history');
    await page.evaluate(()=>window.dispatchEvent(new CustomEvent('workspace-sources',{detail:{sources:[{source_type:'file',document_id:1,filename:'产品设计资料.pdf',excerpt:'来源摘录，用于界面复核。',chunk_id:1}]}})));
    await page.locator('#reference-panel').waitFor({state:'visible'}); await shot(page,'07-citations');
    await page.keyboard.press('Escape'); record('conversation history, Markdown and citation drawer');
    await page.locator('#plans-nav').click(); await page.locator('.plans-dialog[open]').waitFor();
    await page.locator('.plans-empty').waitFor(); await shot(page,'08-schedule'); await page.keyboard.press('Escape');
    record('schedule modal shares theme and preserves its empty-state controls');
    await page.locator('#new-chat').click(); await page.locator('#message-input').fill('界面流式验证');
    await page.locator('.send-button').click();
    await page.locator('.message.assistant').filter({hasText:'中文流式'}).waitFor();
    record('chat submission and Chinese streamed text using mocked response');

    await page.setViewportSize({width:390,height:844});
    await page.locator('#mobile-sidebar-button').click();
    assert(await page.locator('.chat-shell').evaluate(e=>e.inert));
    await shot(page,'09-mobile-navigation');
    await page.locator('#library-nav').click(); await page.locator('#library-view').waitFor({state:'visible'});
    assert(!(await page.locator('.chat-shell').evaluate(e=>e.inert)));
    assert(await page.locator('.sidebar').evaluate(e=>e.inert));
    await noOverflow(page,'library mobile'); await shot(page,'10-mobile-library');
    assert((await page.locator('#knowledge-search-input').boundingBox()).width>300,'mobile file search must stay usable');
    record('390px navigation drawer, page transition, inert cleanup and library layout');
    await page.locator('#return-chat').click(); await page.locator('#new-chat').evaluate(e=>e.click());
    await page.locator('#message-input').fill(''); await noOverflow(page,'chat mobile'); await shot(page,'11-mobile-home');
    await page.locator('#mobile-tools-button').click(); await noOverflow(page,'mobile drawer');
    const rect = await page.locator('#workspace-panel').boundingBox(); assert(rect.x>=0 && rect.x+rect.width<=391);
    await shot(page,'12-mobile-tools'); await page.keyboard.press('Escape'); record('mobile tool drawer stays inside viewport');
    for (const [width,height] of [[320,568],[390,540],[768,900],[1280,720]]) {
      await page.setViewportSize({width,height}); await noOverflow(page,`${width}x${height}`);
      await shot(page,`responsive-${width}x${height}`);
    }
    record('320px, keyboard-height 390px, tablet 768px and 720p responsive bounds');
    await page.setViewportSize({width:1440,height:960});
    failSearch = true; await page.locator('#topbar-search').click();
    await page.locator('#global-search-results').getByText('搜索服务暂不可用，请稍后重试').waitFor();
    failSearch = false; await page.locator('#global-search-results').getByRole('button',{name:'重试'}).click();
    await page.locator('.search-result').first().waitFor(); await page.keyboard.press('Escape');
    record('search API error, visible explanation and working retry');
    failDocuments = true; await page.locator('#library-nav').click();
    await page.locator('#knowledge-list').getByText('资料服务暂不可用，请重试').waitFor();
    failDocuments = false; await page.locator('#knowledge-list').getByRole('button',{name:'重新读取'}).click();
    await page.locator('.knowledge-document').first().waitFor();
    record('knowledge API error explains failure and retries successfully');
    expired = true; await page.locator('#library-nav').click();
    await page.locator('#login-userid').waitFor({state:'visible'});
    await page.locator('#auth-close').click(); assert(!(await page.locator('.app').evaluate(e=>e.inert)));
    record('expired login dialog remains dismissible and does not leave app inert');
    assert.deepEqual(errors,[]); record('no browser JavaScript exceptions');
    fs.writeFileSync(path.join(output,'verification.json'),JSON.stringify({date:new Date().toISOString(),checks,errors,api:'mocked except guest read-only page',realPaidCalls:0,realBusinessWrites:0,mockedWrites:writes},null,2));
    fs.rmSync(path.join(output,'failure.json'),{force:true});
    await context.close();
  } finally { await browser.close(); }
  console.log(`ASTRYX_UI_OK ${checks.length} checks`);
})().catch(e=>{fs.writeFileSync(path.join(output,'failure.json'),JSON.stringify({message:e.stack,checks,errors},null,2));console.error(e);process.exit(1)});
