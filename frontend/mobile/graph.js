/* 手机端知识图谱页:复用 /assets/graph3d.js,与桌面端同一份数据接口。
 *
 * app.js 切到「图谱」页时调用 window.__zhiLoadGraph();模块自己管数据、
 * 详情面板和空状态,不改动聊天/知识库原有逻辑。
 */
import { createGraphView, fetchEntityDetail, fetchDocuments } from '/assets/graph3d.js';

let view = null;
let tokenUsed = '';
let docsLoaded = false;

const $ = (selector) => document.querySelector(selector);

function setStatus(text) {
  const el = $('#graph-status');
  if (!el) return;
  el.textContent = text || '';
  el.hidden = !text;
}

function setHint(text) {
  const el = $('#graph-hint');
  if (!el) return;
  el.textContent = text || '';
  el.hidden = !text;
}

function renderLegend(communities) {
  const box = $('#graph-legend');
  if (!box) return;
  box.replaceChildren();
  (communities || []).slice(0, 8).forEach((community) => {
    const chip = document.createElement('span');
    chip.className = 'graph-chip';
    const dot = document.createElement('i');
    dot.style.background = community.color || '#4cc9f0';
    const label = document.createElement('span');
    label.textContent = `${community.label} ${community.count}`;
    chip.append(dot, label);
    box.appendChild(chip);
  });
}

async function showDetail(node) {
  const sheet = $('#graph-sheet');
  if (!sheet) return;
  if (!node) { sheet.hidden = true; return; }

  $('#gs-name').textContent = node.name;
  $('#gs-meta').textContent = `${node.type || '其他'} · ${node.degree} 条关系`;
  $('#gs-summary').textContent = node.summary || '';
  const box = $('#gs-sources');
  box.textContent = '加载中…';
  sheet.hidden = false;

  try {
    const detail = await fetchEntityDetail(node.id);
    box.replaceChildren();
    if (!detail.sources.length) {
      box.textContent = '还没有关联到具体资料块。';
      return;
    }
    detail.sources.forEach((source) => {
      const button = document.createElement('button');
      button.className = 'graph-source';
      button.textContent = source.filename;
      const small = document.createElement('small');
      small.textContent = [source.heading_path, source.page_no ? `${source.page_no} 页` : '']
        .filter(Boolean).join(' · ') || '原文片段';
      button.appendChild(small);
      button.onclick = () => window.open(`/api/knowledge/documents/${source.document_id}/file`, '_blank');
      box.appendChild(button);
    });
  } catch (error) {
    box.textContent = error.message;
  }
}

async function loadDocuments() {
  if (docsLoaded) return;
  const select = $('#graph-doc');
  if (!select) return;
  try {
    const documents = await fetchDocuments();
    documents.forEach((doc) => {
      const option = document.createElement('option');
      option.value = String(doc.id);
      option.textContent = doc.filename.slice(0, 22);
      select.appendChild(option);
    });
    docsLoaded = true;
  } catch {
    /* 文档列表失败不影响看图 */
  }
}

async function refresh() {
  const token = localStorage.getItem('zhi_mobile_token') || '';
  if (!token) { setHint('登录后才能查看知识图谱。'); return; }

  const canvas = $('#graph-canvas');
  if (!canvas) return;

  if (view && tokenUsed !== token) { view.destroy(); view = null; }
  tokenUsed = token;
  if (!view) {
    view = createGraphView(canvas, { limit: 260, onSelect: showDetail });
    window.addEventListener('resize', () => view && view.resize());
    window.addEventListener('orientationchange', () => setTimeout(() => view && view.resize(), 250));
  }

  setHint('');
  setStatus('正在加载图谱…');
  try {
    const documentId = $('#graph-doc') && $('#graph-doc').value;
    const data = await view.load({ documentId: documentId || null });
    renderLegend(data.communities);
    view.resize();
    if (!data.nodes.length) {
      setStatus('这份资料还没有实体。上传资料后会自动抽取,也可以在电脑上运行 scripts/reindex_knowledge.py 重建。');
    } else if (data.meta && data.meta.truncated) {
      setStatus(`实体较多,只显示了连接最多的 ${data.meta.returned_nodes} 个。`);
    } else {
      setStatus('');
    }
  } catch (error) {
    setStatus(error.message);
  }
}

async function mount() {
  await loadDocuments();
  await refresh();
}

function bind() {
  const select = $('#graph-doc');
  if (select) select.onchange = () => refresh();
  const refreshButton = $('#graph-refresh');
  if (refreshButton) refreshButton.onclick = () => refresh();
  const close = $('#gs-close');
  if (close) close.onclick = () => { if (view) view.clearSelection(); $('#graph-sheet').hidden = true; };
}

window.__zhiLoadGraph = mount;

if (document.readyState === 'loading') {
  document.addEventListener('DOMContentLoaded', bind);
} else {
  bind();
}
