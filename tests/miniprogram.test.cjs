const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');
const { Utf8Decoder } = require('../miniprogram/utils/utf8');
const { markdownNodes } = require('../miniprogram/utils/markdown');
const { normalizeBaseUrl } = require('../miniprogram/utils/config');
const { getBaseUrl } = require('../miniprogram/utils/config');
const { describeNetworkError } = require('../miniprogram/utils/network');
const arrayBuffer = value => Uint8Array.from(Buffer.from(value)).buffer;

test('Chinese and emoji survive every possible network split', () => {
  const sample = '智识库：你好 👋\n```python\nprint("中文")\n```';
  const bytes = Buffer.from(sample);
  for (let size = 1; size <= bytes.length; size++) {
    const decoder = new Utf8Decoder(); let output = '';
    for (let i = 0; i < bytes.length; i += size) output += decoder.decode(arrayBuffer(bytes.subarray(i, i + size)));
    output += decoder.decode(undefined, true);
    assert.equal(output, sample);
  }
});
test('Malformed UTF-8 is replaced without crashing or swallowing following text', () => {
  const decoder = new Utf8Decoder();
  assert.equal(decoder.decode(arrayBuffer([0xff, 0x61]), true), '\ufffda');
  assert.ok(new Utf8Decoder().decode(arrayBuffer([0xe4]), true).includes('\ufffd'));
});
test('Markdown creates safe nodes with headings, lists and literal fenced code', () => {
  const nodes = markdownNodes('# 标题\n- **重点**\n```html\n<script>alert(1)</script>\n```');
  assert.ok(JSON.stringify(nodes).includes('strong'));
  assert.equal(nodes[2].children[1].children[0].text, '<script>alert(1)</script>');
  assert.ok(!JSON.stringify(nodes).includes('"name":"script"'));
});
test('Server address validation prevents path confusion and invalid ports', () => {
  assert.equal(normalizeBaseUrl(' http://192.168.1.2:8004/ '), 'http://192.168.1.2:8004');
  for (const url of ['http://x/api', 'ftp://x', 'http://x:70000', 'http://user:password@x']) assert.throws(() => normalizeBaseUrl(url));
});
test('Real phones migrate loopback to LAN while simulator and custom servers stay unchanged', () => {
  let saved = '', platform = 'ios';
  global.wx = { getStorageSync: () => saved, getDeviceInfo: () => ({ platform }) };
  const lan = require('../miniprogram/demo.config').lanBaseUrl;
  assert.equal(getBaseUrl(), lan);
  saved = 'http://127.0.0.1:8002'; assert.equal(getBaseUrl(), lan);
  platform = 'devtools'; assert.equal(getBaseUrl(), saved);
  platform = 'android'; saved = 'https://example.com'; assert.equal(getBaseUrl(), saved);
});
test('WeChat domain rejection is distinguished from transport timeout', () => {
  assert.match(describeNetworkError({ errMsg: 'request:fail url not in domain list' }, 'http://192.168.1.2:8004'), /开启开发调试/);
  assert.match(describeNetworkError({ errMsg: 'request:fail timeout' }, 'http://192.168.1.2:8004'), /连接超时/);
});
test('App startup and every page load with WeChat JS-only require semantics', () => {
  const root = path.resolve(__dirname, '../miniprogram'), cache = new Map(), pages = [];
  let app, target;
  const nativeWx = { getStorageSync: () => '', getDeviceInfo: () => ({ platform: 'ios' }), navigateTo: options => target = options.url };
  function load(file) {
    if (cache.has(file)) return cache.get(file).exports;
    const module = { exports: {} }; cache.set(file, module);
    vm.runInNewContext(fs.readFileSync(file, 'utf8'), {
      module, exports: module.exports, wx: nativeWx,
      App: definition => app = definition, Page: definition => pages.push(definition),
      getApp: () => app, getCurrentPages: () => [{ route: 'pages/chat/index' }],
      require: name => {
        // WeChat adds .js, including after a .json suffix; Node JSON imports must fail.
        const resolved = path.resolve(path.dirname(file), name.endsWith('.js') ? name : name + '.js');
        assert.ok(resolved.startsWith(root + path.sep), 'Module must be packaged within the mini-program');
        return load(resolved);
      }
    }, { filename: file });
    return module.exports;
  }
  load(path.join(root, 'app.js')); app.onLaunch();
  const routes = JSON.parse(fs.readFileSync(path.join(root, 'app.json'), 'utf8')).pages;
  routes.forEach(route => load(path.join(root, route + '.js')));
  assert.equal(pages.length, 4);
  const chat = pages[0]; chat.setData = values => Object.assign(chat.data, values); chat.onShow();
  assert.equal(target, '/pages/login/index');
  assert.equal(pages[3].data.busy, false);
});

function mockWx(scenario) {
  const storage = new Map([['access_token', 'test-token'], ['userid', 123]]);
  let redirects = 0;
  global.getApp = () => ({ globalData: { conversationId: null } });
  global.getCurrentPages = () => [{ route: 'pages/chat/index' }];
  global.wx = {
    getStorageSync: key => storage.get(key), setStorageSync: (key, value) => storage.set(key, value), removeStorageSync: key => storage.delete(key),
    navigateTo: () => redirects++,
    base64ToArrayBuffer: value => arrayBuffer(Buffer.from(value, 'base64')),
    request(options) {
      let chunkListener, headerListener;
      const task = { onChunkReceived(fn) { chunkListener = fn; }, onHeadersReceived(fn) { headerListener = fn; }, abort() { options.fail({ errMsg: 'request:fail abort' }); } };
      setImmediate(() => scenario({ options, chunk: data => chunkListener && chunkListener({ data: arrayBuffer(data) }), header: (statusCode, header = {}) => headerListener && headerListener({ statusCode, header }) }));
      return task;
    }
  };
  return { storage, redirects: () => redirects };
}
const api = require('../miniprogram/utils/api');
test('Stream emits chunks once and decodes source header without losing Chinese', async () => {
  const source = [{ filename: '求职资料.txt', excerpt: '中文引用', chunk_id: 1 }];
  const header = { 'X-Knowledge-Sources': Buffer.from(JSON.stringify(source)).toString('base64url') };
  mockWx(({ options, chunk, header: emitHeader }) => {
    assert.equal(options.enableChunked, true);
    emitHeader(200, header); const bytes = Buffer.from('你好👋');
    for (const byte of bytes) chunk([byte]);
    options.success({ statusCode: 200, header, data: arrayBuffer(bytes) });
  });
  let citations;
  const stream = api.streamChat('/api/chat/stream', {}, { onSources: value => citations = value });
  assert.equal(await stream.promise, '你好👋'); assert.deepEqual(citations, source);
});
test('Final buffer fallback works when the simulator does not emit chunks', async () => {
  mockWx(({ options }) => options.success({ statusCode: 200, header: {}, data: arrayBuffer('整段回答') }));
  assert.equal(await api.streamChat('/api/chat/stream', {}).promise, '整段回答');
});
test('Chunks that precede headers are buffered and later decoded once', async () => {
  mockWx(({ options, chunk, header }) => { chunk('中文'); header(200); options.success({ statusCode: 200, data: arrayBuffer('中文') }); });
  assert.equal(await api.streamChat('/api/chat/stream', {}).promise, '中文');
});
test('Error bodies cannot appear as assistant answers; expired login clears session', async () => {
  const mock = mockWx(({ options, chunk, header }) => {
    header(401); chunk('{"detail":"expired"}'); options.success({ statusCode: 401, data: arrayBuffer('{"detail":"expired"}') });
  });
  let output = '';
  await assert.rejects(api.streamChat('/api/chat/stream', {}, { onText: text => output = text }).promise, /登录已过期/);
  assert.equal(output, ''); assert.equal(mock.storage.has('access_token'), false); assert.equal(mock.redirects(), 1);
});
test('Timeout and stop produce recoverable messages', async () => {
  mockWx(({ options }) => options.fail({ errMsg: 'request:fail timeout' }));
  await assert.rejects(api.streamChat('/api/chat/stream', {}).promise, /超时/);
  mockWx(() => {}); const stream = api.streamChat('/api/chat/stream', {}); stream.abort();
  await assert.rejects(stream.promise, /停止/);
});

function instantiateChat() {
  let definition;
  global.Page = value => definition = value;
  delete require.cache[require.resolve('../miniprogram/pages/chat/index')];
  require('../miniprogram/pages/chat/index');
  const page = { ...definition, data: JSON.parse(JSON.stringify(definition.data)), visible: true, epoch: 1, scrollBottom() {} };
  page.setData = update => {
    for (const [key, value] of Object.entries(update)) {
      const nested = key.match(/^messages\[(\d+)\]\.(.+)$/);
      if (nested) page.data.messages[+nested[1]][nested[2]] = value;
      else page.data[key] = value;
    }
  };
  return page;
}
test('Retry regenerates committed question without sending another user message', async () => {
  mockWx(() => {});
  const app = { globalData: { conversationId: 42 } }; global.getApp = () => app;
  const page = instantiateChat(), originalRequest = api.request, originalStream = api.streamChat;
  const history = [{ id: 1, role: 'user', content: '问题' }];
  let route, payload;
  api.request = async () => ({ data: history });
  api.streamChat = (path, data, handlers) => { route = path; payload = data; handlers.onText('回答'); return { promise: Promise.resolve('回答'), abort() {} }; };
  try {
    await page.run('问题', true);
    assert.equal(route, '/api/chat/regenerate'); assert.equal('message' in payload, false);
    assert.equal(page.data.messages.filter(m => m.role === 'user').length, 1);
  } finally { api.request = originalRequest; api.streamChat = originalStream; clearTimeout(page.renderTimer); }
});
test('Retry recovers an already completed answer without invoking model again', async () => {
  mockWx(() => {}); global.getApp = () => ({ globalData: { conversationId: 42 } });
  const page = instantiateChat(), originalRequest = api.request, originalStream = api.streamChat;
  api.request = async () => ({ data: [{ id: 1, role: 'user', content: '问题' }, { id: 2, role: 'assistant', content: '已有回答' }] });
  api.streamChat = () => { throw new Error('must not invoke model'); };
  try { await page.run('问题', true); assert.equal(page.data.messages[1].content, '已有回答'); assert.equal(page.data.sending, false); }
  finally { api.request = originalRequest; api.streamChat = originalStream; }
});
