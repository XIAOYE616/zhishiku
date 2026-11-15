/* 手机端图谱 / 聊天导入 / 分类整理 / 记忆 的浏览器回归。
 *
 * 依赖:Playwright(通过 NODE_PATH 指定)、已运行的 start_mobile.ps1(8006)。
 * 运行:NODE_PATH=<playwright> node tests/check_mobile_graph.cjs
 *
 * 全部接口用假数据,不会写入真实账号。
 */
// 优先用完整 playwright;只装了 playwright-core 时退化为驱动系统 Edge。
let playwright;
try {
  playwright = require('playwright');
} catch {
  playwright = require('playwright-core');
}
const { chromium } = playwright;
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');

const output = path.resolve(__dirname, '../logs/mobile-check');
fs.mkdirSync(output, { recursive: true });

const GRAPH = {
  nodes: [
    { id: '1', name: 'FastAPI', type: '技术', degree: 3, mentions: 5, community: 0, summary: 'Web 框架' },
    { id: '2', name: 'Starlette', type: '技术', degree: 2, mentions: 3, community: 0, summary: 'ASGI 工具库' },
    { id: '3', name: '检索', type: '概念', degree: 1, mentions: 2, community: 1, summary: '' },
  ],
  links: [
    { source: '1', target: '2', type: '依赖', weight: 2 },
    { source: '1', target: '3', type: '关联', weight: 1 },
  ],
  communities: [
    { id: 0, label: 'FastAPI', count: 2, color: '#4cc9f0', members: ['1', '2'] },
    { id: 1, label: '检索', count: 1, color: '#f72585', members: ['3'] },
  ],
  meta: { document_id: null, total_nodes: 3, returned_nodes: 3, returned_links: 2, truncated: false },
};

const DETAIL = {
  id: '1', name: 'FastAPI', type: '技术', summary: 'Web 框架', mentions: 5,
  relations: [],
  sources: [{ document_id: 1, chunk_id: 2, filename: '设计说明.md', heading_path: '架构', page_no: null, snippet: '…' }],
};

const DOCUMENTS = [
  { id: 1, filename: '设计说明.md', file_type: 'txt', chunk_count: 3, collection_id: null, source_kind: 'file', tags: [] },
  { id: 2, filename: '豆包-检索排查.md', file_type: 'txt', chunk_count: 2, collection_id: null, source_kind: 'chat', tags: ['豆包'] },
];

(async () => {
  const browser = await chromium.launch({
    headless: true,
    channel: 'msedge',
    args: ['--enable-unsafe-swiftshader'],   // 无 GPU 时也允许软件 WebGL
  });
  const results = [];
  try {
    for (const width of [320, 375, 390, 430]) {
      const context = await browser.newContext({
        viewport: { width, height: 844 },
        deviceScaleFactor: 1,
        isMobile: true,
        hasTouch: true,
      });
      const page = await context.newPage();
      const errors = [];
      page.on('pageerror', (error) => errors.push(error.message));

      const calls = { graph: [], collectionPut: null, chatImport: 0, memoryPost: 0, memoryDelete: 0 };
      let collections = [{ id: 1, name: '课程资料', document_count: 1 }];
      let memories = [{ id: 5, content: '我习惯用 VS Code', source: 'chat', created_at: '2026-11-13T20:00:00' }];

      await page.route('**/api/**', async (route) => {
        const request = route.request();
        const url = new URL(request.url());
        const routePath = url.pathname;
        const method = request.method();
        const body = request.postDataJSON ? request.postDataJSON.bind(request) : () => ({});
        let status = 200;
        let payload = {};

        if (routePath === '/api/user/login') payload = { access_token: 'graph-test-token' };
        else if (routePath === '/api/user/me') payload = { userid: 10086 };
        else if (routePath === '/api/conversations') payload = { data: [] };
        else if (routePath === '/api/knowledge/documents' && method === 'GET') payload = { data: DOCUMENTS };
        else if (routePath === '/api/knowledge/graph') {
          calls.graph.push(url.search);
          payload = GRAPH;
        } else if (routePath.startsWith('/api/knowledge/graph/entities/')) payload = DETAIL;
        else if (routePath === '/api/knowledge/collections' && method === 'GET') payload = { data: collections };
        else if (routePath === '/api/knowledge/collections' && method === 'POST') {
          collections = [...collections, { id: 2, name: body().name, document_count: 0 }];
          payload = { id: 2, name: body().name, document_count: 0 };
        } else if (routePath === '/api/knowledge/documents/1/collection' && method === 'PUT') {
          calls.collectionPut = body();
          payload = { document_id: 1, collection_id: body().collection_id };
        } else if (routePath === '/api/knowledge/import/chat' && method === 'POST') {
          calls.chatImport += 1;
          payload = { status: 'created', conversations: 1, turns: 12, queued: 'queued', documents: [] };
        } else if (routePath === '/api/memory' && method === 'GET') payload = { data: memories };
        else if (routePath === '/api/memory' && method === 'POST') {
          calls.memoryPost += 1;
          memories = [{ id: 6, content: body().content, source: 'manual', created_at: '2026-11-13T21:00:00' }, ...memories];
          payload = { id: 6, content: body().content, created: true, message: '已记住' };
        } else if (routePath.startsWith('/api/memory/') && method === 'DELETE') {
          calls.memoryDelete += 1;
          memories = memories.filter((item) => String(item.id) !== routePath.split('/').pop());
          payload = { message: '已删除' };
        } else if (routePath === '/api/knowledge/upload') payload = { task_id: 1, filename: 'x.txt', status: 'created' };
        else if (routePath.startsWith('/api/knowledge/tasks/')) payload = { status: 'completed', progress: 100, stage: '已就绪' };
        else { status = 404; payload = { detail: `Unexpected test request ${method} ${routePath}` }; }

        await route.fulfill({ status, contentType: 'application/json', body: JSON.stringify(payload) });
      });

      page.on('dialog', (dialog) => dialog.accept());

      async function noOverflow() {
        assert(
          await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth),
          `horizontal overflow at ${width}`
        );
      }

      async function waitFor(predicate, message, timeout = 6000) {
        const started = Date.now();
        while (Date.now() - started < timeout) {
          if (predicate()) return;
          await page.waitForTimeout(100);
        }
        throw new Error(`等待超时:${message}`);
      }

      await page.goto('http://127.0.0.1:8006/mobile/');
      await page.locator('#auth-dialog').waitFor({ state: 'visible' });
      await page.locator('#auth-user').fill('10086');
      await page.locator('#auth-password').fill('test-only');
      await page.locator('#auth-submit').click();
      await page.locator('#auth-dialog').waitFor({ state: 'hidden' });

      // 1. 图谱页:请求参数 + 画布 + 图例
      await page.locator('[data-tab=graph]').click();
      await page.locator('#graph-canvas canvas').waitFor({ state: 'attached', timeout: 25000 });
      await page.waitForFunction(() => document.querySelectorAll('#graph-legend .graph-chip').length > 0);
      assert(calls.graph.length > 0, '没有请求图谱接口');
      assert(calls.graph[0].includes('limit=260'), `手机端应限制节点数: ${calls.graph[0]}`);
      assert.equal(await page.locator('#graph-legend .graph-chip').count(), 2);
      await page.waitForTimeout(1400);   // 等镜头 zoomToFit 完成,截图才有意义
      await noOverflow();
      await page.screenshot({ path: path.join(output, `graph-${width}.png`) });

      // 2. 分类整理:移动资料会发 PUT
      await page.locator('[data-tab=knowledge]').click();
      await page.locator('#library-organize').click();
      await page.locator('#library-sheet').waitFor({ state: 'visible' });
      await page.locator('#ls-list .ls-select').first().selectOption('1');
      await waitFor(() => Boolean(calls.collectionPut), '移动资料没有发 PUT');
      assert.equal(calls.collectionPut.collection_id, 1, 'PUT 里的 collection_id 不对');
      await page.locator('#ls-close').click();

      // 3. 导入聊天记录:选文件 -> POST -> 状态文案
      await page.locator('#chat-file').setInputFiles({
        name: '豆包记录.txt',
        mimeType: 'text/plain',
        buffer: Buffer.from('用户: 检索为什么不准\n豆包: 切分太粗。\n'),
      });
      await page.waitForFunction(() => document.querySelector('#import-status').textContent.includes('已导入'));
      assert.equal(calls.chatImport, 1);

      // 4. 记忆:查看 -> 新增 -> 删除
      await page.locator('#account-open').click();
      await page.locator('#memory-open').click();
      await page.locator('#memory-sheet').waitFor({ state: 'visible' });
      await page.locator('#memory-input').fill('我习惯用 VS Code');
      await page.locator('#memory-add').click();
      await page.waitForFunction(() => document.querySelectorAll('#memory-list .ls-row').length >= 2);
      assert.equal(calls.memoryPost, 1);
      await page.locator('#memory-list .ls-row .ls-tag').first().click();
      await page.waitForFunction(() => document.querySelectorAll('#memory-list .ls-row').length === 1);
      assert.equal(calls.memoryDelete, 1);
      await page.locator('#memory-close').click();
      await noOverflow();

      assert.deepEqual(errors, [], `页面脚本错误: ${errors.join(' | ')}`);
      results.push({ width, passed: true, graphCalls: calls.graph.length });
      await context.close();
    }

    fs.writeFileSync(path.join(output, 'graph-results.json'), JSON.stringify(results, null, 2));
    console.log(JSON.stringify(results));
  } finally {
    await browser.close();
  }
})().catch((error) => {
  console.error(error);
  process.exit(1);
});
