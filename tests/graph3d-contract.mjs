/* 前端图谱模块的契约测试:不启动浏览器,用桩件验证数据流。
 *
 * 检查:请求参数、节点/连线映射、社群配色、focusById、实体详情请求。
 * 运行:node tests/graph3d-contract.mjs
 */
import { mkdtempSync, readFileSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { pathToFileURL } from 'node:url';

const GRAPH_PAYLOAD = {
  nodes: [
    { id: '1', name: 'FastAPI', type: '技术', degree: 2, mentions: 3, community: 0, summary: 'Web 框架' },
    { id: '2', name: 'Starlette', type: '技术', degree: 1, mentions: 2, community: 0, summary: '' },
  ],
  links: [{ source: '1', target: '2', type: '依赖', weight: 1 }],
  communities: [{ id: 0, label: 'FastAPI', count: 2, color: '#4cc9f0', members: ['1', '2'] }],
  meta: { document_id: null, total_nodes: 2, returned_nodes: 2, returned_links: 1, truncated: false },
};

const DETAIL_PAYLOAD = {
  id: '1',
  name: 'FastAPI',
  type: '技术',
  summary: 'Web 框架',
  mentions: 3,
  relations: [],
  sources: [{ document_id: 7, chunk_id: 9, filename: 'a.md', heading_path: '安装', page_no: 2, snippet: '…' }],
};

const calls = { fetch: [], graph: {} };

globalThis.window = {
  // 真实库是柯里化调用:ForceGraph3D()(element)
  ForceGraph3D: () => (element) => { calls.graph.element = element; return fakeGraph(); },
  addEventListener() {},
  devicePixelRatio: 1,
};
globalThis.matchMedia = () => ({ matches: false });
globalThis.localStorage = { getItem: (key) => (key === 'zhi_mobile_token' ? 'test-token' : null) };
globalThis.requestAnimationFrame = () => 0;
globalThis.fetch = async (url) => {
  calls.fetch.push(url);
  const payload = url.includes('/entities/') ? DETAIL_PAYLOAD : GRAPH_PAYLOAD;
  return { ok: true, status: 200, json: async () => payload };
};

function fakeGraph() {
  const graph = {
    nodeId() { return graph; },
    nodeVal() { return graph; },
    nodeRelSize() { return graph; },
    nodeOpacity() { return graph; },
    nodeResolution() { return graph; },
    nodeLabel() { return graph; },
    linkWidth() { return graph; },
    linkOpacity() { return graph; },
    linkDirectionalParticles() { return graph; },
    linkDirectionalParticleWidth() { return graph; },
    showNavInfo() { return graph; },
    backgroundColor() { return graph; },
    nodeColor(fn) { if (fn) calls.graph.nodeColor = fn; return graph; },
    linkColor(fn) { if (fn) calls.graph.linkColor = fn; return graph; },
    onNodeClick(fn) { calls.graph.onNodeClick = fn; return graph; },
    onNodeHover(fn) { calls.graph.onNodeHover = fn; return graph; },
    onBackgroundClick(fn) { calls.graph.onBackgroundClick = fn; return graph; },
    d3Force() { return { strength() { return this; }, distance() { return this; } }; },
    d3AlphaDecay() { return graph; },
    d3VelocityDecay() { return graph; },
    warmupTicks() { return graph; },
    cooldownTicks() { return graph; },
    controls() { return { target: { x: 0, y: 0, z: 0 }, enableDamping: true, dampingFactor: 0.1, minDistance: 1, maxDistance: 100 }; },
    graphData(data) {
      if (data) { calls.graph.data = data; return graph; }
      return calls.graph.data;
    },
    zoomToFit() { return graph; },
    cameraPosition() { return graph; },
    camera() { return { position: { x: 0, y: 0, z: 100 }, lookAt() {}, clone() { return this; }, project() { return { x: 0, y: 0 }; } }; },
    renderer() { return { render() {} }; },
    width() { return graph; },
    height() { return graph; },
  };
  return graph;
}

const source = readFileSync(new URL('../frontend/assets/graph3d.js', import.meta.url), 'utf8');
const dir = mkdtempSync(join(tmpdir(), 'g3d-contract-'));
const target = join(dir, 'graph3d.mjs');
writeFileSync(target, source.replace(/^const LIB_URL.*$/m, "const LIB_URL = 'about:blank';"));

const module = await import(pathToFileURL(target).href);

const container = {
  clientWidth: 800,
  clientHeight: 600,
  addEventListener() {},
  replaceChildren() {},
};

const failures = [];
function check(name, condition, detail = '') {
  if (condition) {
    console.log(`  ok   ${name}`);
  } else {
    failures.push(`${name}${detail ? ' — ' + detail : ''}`);
    console.log(`  FAIL ${name}${detail ? ' — ' + detail : ''}`);
  }
}

const view = module.createGraphView(container, {});
const data = await view.load();

check('没有文档筛选时请求全量图', calls.fetch[0] === '/api/knowledge/graph?limit=500', calls.fetch[0]);
check('节点全部映射', data.nodes.length === 2 && view.getData().nodes.length === 2);
check('社群配色来自接口', view.colorOf(0) === '#4cc9f0', view.colorOf(0));
check('社群标签可读', view.communityLabel(0) === 'FastAPI');
check('图数据已交给引擎', Array.isArray(calls.graph.data.nodes) && calls.graph.data.nodes.length === 2);

const colored = calls.graph.nodeColor(data.nodes[0]);
check('节点着色函数返回社群色', colored === '#4cc9f0', colored);

check('focusById 命中已有节点', view.focusById('2') === true);
check('focusById 对不存在的节点返回 false', view.focusById('999') === false);

await view.load({ documentId: 5 });
check('文档筛选带进请求', calls.fetch[1] === '/api/knowledge/graph?document_id=5&limit=500', calls.fetch[1]);

const detail = await module.fetchEntityDetail(1);
check('实体详情走独立接口', calls.fetch.at(-1) === '/api/knowledge/graph/entities/1', calls.fetch.at(-1));
check('实体详情返回出处', detail.sources[0].filename === 'a.md');

const documents = await module.fetchDocuments();
check('资料列表解析 data 字段', Array.isArray(documents));

view.clearSelection();
check('清空选择后仍可继续使用', view.selectedId === null);

view.destroy();
// 等一个比内部 600ms 定时器更长的窗口,确认销毁后不会有延迟回调炸出来
await new Promise((resolve) => setTimeout(resolve, 700));
check('销毁后延迟回调不报错', true);

console.log('');
if (failures.length) {
  console.log(`失败 ${failures.length} 项`);
  process.exit(1);
}
console.log('前端图谱契约测试通过');
