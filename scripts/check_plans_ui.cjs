// Local acceptance only. A short-lived local test JWT is passed through the environment.
const { chromium } = require('playwright');
const fs = require('fs');
const path = require('path');
const assert = require('assert/strict');
const root = path.resolve(__dirname, '..');
const output = path.join(root, 'logs', 'plans-ui');
fs.mkdirSync(output, {recursive:true});
const token = process.env.ZHI_TEST_TOKEN;
if (!token) throw new Error('ZHI_TEST_TOKEN is required');
(async()=>{
  const browser=await chromium.launch({channel:'msedge',headless:true});
  const context=await browser.newContext({viewport:{width:1280,height:900}});
  await context.addInitScript(value=>localStorage.setItem('access_token',value),token);
  const page=await context.newPage();
  const errors=[];page.on('pageerror',error=>errors.push(error.message));
  const prefix='日程界面验收-'+Date.now();
  const headers={Authorization:`Bearer ${token}`};
  let today='';
  try {
    await page.goto('http://127.0.0.1:8002/');
    await page.waitForFunction(()=>document.querySelector('#user-name')?.textContent.includes('10086'));
    await page.locator('#plans-nav').click();
    const modal=page.locator('.plans-dialog');
    await modal.locator('.plans-status').filter({hasText:'已同步到服务器'}).waitFor();
    today=await modal.locator('input[name=planned_date]').inputValue();
    await modal.locator('input[name=title]').fill(prefix);
    await modal.locator('input[name=planned_time]').fill('09:30');
    await modal.getByRole('button',{name:'添加计划',exact:true}).click();
    let row=modal.locator('li.plans-task').filter({hasText:prefix});
    await row.waitFor();
    if(process.env.ZHI_DEVICE_TEST_KEY){
      const deviceHeaders={'X-Device-Key':process.env.ZHI_DEVICE_TEST_KEY};
      let r=await context.request.get('http://127.0.0.1:8005/api/device/agenda/items',{headers:deviceHeaders});assert(r.ok());
      const task=(await r.json()).tasks.find(t=>t.title===prefix);assert(task);
      r=await context.request.patch('http://127.0.0.1:8005/api/device/agenda/'+task.id,{headers:deviceHeaders,data:{base_revision:task.revision,completed:true}});assert(r.ok());
      await page.waitForFunction(title=>[...document.querySelectorAll('li.plans-task.completed')].some(n=>n.textContent.includes(title)),prefix,{timeout:15000});
      await row.locator('input[type=checkbox]').uncheck();
      await page.waitForFunction(title=>[...document.querySelectorAll('li.plans-task:not(.completed)')].some(n=>n.textContent.includes(title)),prefix);
      r=await context.request.get('http://127.0.0.1:8005/api/device/agenda/items',{headers:deviceHeaders});assert.equal((await r.json()).tasks.find(t=>t.id===task.id).completed,false);
      console.log('DEVICE_WRITE_TO_BROWSER_AUTO_REFRESH_OK');
    }
    await row.locator('input[type=checkbox]').check();
    await page.waitForFunction(title=>[...document.querySelectorAll('li.plans-task.completed')].some(n=>n.textContent.includes(title)),prefix);
    await page.reload();
    await page.waitForFunction(()=>document.querySelector('#user-name')?.textContent.includes('10086'));
    await page.locator('#plans-nav').click();
    await modal.locator('li.plans-task.completed').filter({hasText:prefix}).waitFor();
    row=modal.locator('li.plans-task').filter({hasText:prefix});
    await row.getByRole('button',{name:'编辑',exact:true}).click();
    await modal.locator('input[name=title]').fill(prefix+' 已编辑');
    await modal.getByRole('button',{name:'保存修改',exact:true}).click();
    await modal.locator('.plans-task-title').filter({hasText:prefix+' 已编辑'}).waitFor();
    await modal.getByRole('tab',{name:/昨日完成/}).click();
    assert.equal(await modal.locator('.plans-form').isVisible(),false);
    await modal.getByRole('tab',{name:/今日计划/}).click();
    assert.equal(await modal.locator('.plans-form').isVisible(),true);
    await context.setOffline(true);
    await modal.locator('input[name=title]').fill(prefix+' 离线未保存');
    await modal.getByRole('button',{name:'添加计划',exact:true}).click();
    await modal.locator('.plans-status[data-error=true]').waitFor();
    assert((await modal.locator('.plans-status').textContent()).includes('改动尚未保存'));
    assert.equal(await modal.locator('input[name=title]').inputValue(),prefix+' 离线未保存');
    await context.setOffline(false);
    await modal.locator('input[name=title]').fill('');
    await modal.locator('.plans-close').click();
    await page.locator('#plans-nav').click();
    await modal.locator('.plans-status').filter({hasText:'已同步到服务器'}).waitFor();
    await page.screenshot({path:path.join(output,'desktop.png')});
    await page.setViewportSize({width:390,height:844});
    const box=await modal.boundingBox();assert(box.x>=0 && box.x+box.width<=391);
    await page.screenshot({path:path.join(output,'narrow.png')});
    await modal.locator('.plans-close').click();
    await page.setViewportSize({width:1280,height:900});
    assert.equal(await modal.isVisible(),false);
    assert.deepEqual(errors,[]);
    console.log('UI_ACCEPTANCE_OK: create, complete, reload, edit, tabs, offline-save, narrow-layout, close');
  } finally {
    if(today){
      const response=await context.request.get('http://127.0.0.1:8002/api/plans?day='+today,{headers});
      if(response.ok())for(const task of (await response.json()).tasks){
        if(task.title.startsWith(prefix))await context.request.delete('http://127.0.0.1:8002/api/plans/'+task.id,{headers,data:{base_revision:task.revision}});
      }
    }
    await browser.close();
  }
})().catch(error=>{console.error(error.message);process.exitCode=1});
