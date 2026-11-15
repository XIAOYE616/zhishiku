/* 手机端「分类整理」:新建集合、把资料移进/移出集合、改标签。
 *
 * 独立模块:只读写 /api/knowledge/collections 与 /api/knowledge/documents,
 * 不依赖 app.js 里的列表渲染逻辑。
 */
const $ = (selector) => document.querySelector(selector);
const TOKEN = () => localStorage.getItem('zhi_mobile_token') || '';

let collections = [];
let documents = [];

async function api(path, options = {}) {
  const response = await fetch(path, {
    ...options,
    headers: {
      Authorization: `Bearer ${TOKEN()}`,
      ...(options.body ? { 'Content-Type': 'application/json' } : {}),
      ...(options.headers || {}),
    },
    cache: 'no-store',
  });
  const payload = await response.json().catch(() => ({}));
  if (!response.ok) throw new Error(payload.detail || '请求失败');
  return payload;
}

function setStatus(text, tone) {
  const el = $('#ls-status');
  if (!el) return;
  el.textContent = text || '';
  el.hidden = !text;
  el.style.color = tone === 'error' ? '#b42318' : '';
}

async function reload() {
  if (!TOKEN()) { setStatus('请先登录。', 'error'); return; }
  try {
    const [collectionPayload, documentPayload] = await Promise.all([
      api('/api/knowledge/collections'),
      api('/api/knowledge/documents'),
    ]);
    collections = collectionPayload.data || [];
    documents = documentPayload.data || [];
    render();
    setStatus('');
  } catch (error) {
    setStatus(error.message, 'error');
  }
}

function render() {
  const list = $('#ls-list');
  if (!list) return;
  list.replaceChildren();

  const groups = new Map();
  collections.forEach((collection) => groups.set(collection.id, []));
  groups.set(null, []);
  documents.forEach((doc) => {
    const key = doc.collection_id ?? null;
    if (!groups.has(key)) groups.set(key, []);
    groups.get(key).push(doc);
  });

  const order = [...collections.map((item) => item.id), null];
  order.forEach((collectionId) => {
    const items = groups.get(collectionId) || [];
    if (collectionId === null && !items.length) return;
    const collection = collections.find((item) => item.id === collectionId);

    const header = document.createElement('div');
    header.className = 'ls-group';
    const name = document.createElement('strong');
    name.textContent = collection ? collection.name : '未分类';
    const count = document.createElement('span');
    count.textContent = `${items.length} 份`;
    header.append(name, count);

    if (collection) {
      const remove = document.createElement('button');
      remove.className = 'ls-remove';
      remove.textContent = '删除集合';
      remove.onclick = async () => {
        if (!confirm(`删除分类「${collection.name}」?资料会回到未分类,不会被删除。`)) return;
        try {
          await api(`/api/knowledge/collections/${collection.id}`, { method: 'DELETE' });
          await reload();
        } catch (error) {
          setStatus(error.message, 'error');
        }
      };
      header.appendChild(remove);
    }
    list.appendChild(header);

    if (!items.length) {
      const empty = document.createElement('p');
      empty.className = 'ls-empty';
      empty.textContent = '还没有资料';
      list.appendChild(empty);
      return;
    }

    items.forEach((doc) => list.appendChild(row(doc)));
  });
}

function row(doc) {
  const wrapper = document.createElement('div');
  wrapper.className = 'ls-row';

  const title = document.createElement('div');
  title.className = 'ls-title';
  title.textContent = doc.filename;
  const meta = document.createElement('small');
  meta.textContent = [
    doc.source_kind === 'chat' ? '聊天记录' : doc.file_type,
    doc.tags && doc.tags.length ? doc.tags.join(' / ') : '',
  ].filter(Boolean).join(' · ');
  title.appendChild(meta);

  const select = document.createElement('select');
  select.className = 'ls-select';
  const none = document.createElement('option');
  none.value = '';
  none.textContent = '未分类';
  select.appendChild(none);
  collections.forEach((collection) => {
    const option = document.createElement('option');
    option.value = String(collection.id);
    option.textContent = collection.name;
    select.appendChild(option);
  });
  select.value = doc.collection_id ? String(doc.collection_id) : '';
  select.onchange = async () => {
    try {
      await api(`/api/knowledge/documents/${doc.id}/collection`, {
        method: 'PUT',
        body: JSON.stringify({
          collection_id: select.value ? Number(select.value) : null,
        }),
      });
      await reload();
    } catch (error) {
      setStatus(error.message, 'error');
    }
  };

  const tagButton = document.createElement('button');
  tagButton.className = 'ls-tag';
  tagButton.textContent = '标签';
  tagButton.onclick = async () => {
    const current = (doc.tags || []).join(',');
    const input = prompt('标签用逗号分隔(留空表示清空)', current);
    if (input === null) return;
    const tags = input.split(/[,，、]/).map((item) => item.trim()).filter(Boolean);
    try {
      await api(`/api/knowledge/documents/${doc.id}/tags`, {
        method: 'PUT',
        body: JSON.stringify({ tags }),
      });
      await reload();
    } catch (error) {
      setStatus(error.message, 'error');
    }
  };

  wrapper.append(title, select, tagButton);
  return wrapper;
}

async function createCollection() {
  const input = $('#ls-name');
  const name = input.value.trim();
  if (!name) { setStatus('先写一个分类名称。', 'error'); return; }
  try {
    await api('/api/knowledge/collections', {
      method: 'POST',
      body: JSON.stringify({ name }),
    });
    input.value = '';
    await reload();
  } catch (error) {
    setStatus(error.message, 'error');
  }
}

function open() {
  const sheet = $('#library-sheet');
  if (!sheet) return;
  sheet.hidden = false;
  reload();
}

function bind() {
  const trigger = $('#library-organize');
  if (trigger) trigger.onclick = open;
  const close = $('#ls-close');
  if (close) close.onclick = () => { $('#library-sheet').hidden = true; };
  const create = $('#ls-create');
  if (create) create.onclick = createCollection;
  const name = $('#ls-name');
  if (name) name.onkeydown = (event) => { if (event.key === 'Enter') createCollection(); };
}

if (document.readyState === 'loading') {
  document.addEventListener('DOMContentLoaded', bind);
} else {
  bind();
}
