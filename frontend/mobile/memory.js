/* 手机端「我的记忆」:查看、添加、删除用户明确要求记住的内容。
 *
 * 记忆不会自动抽取 —— 只有在这里添加,或在对话里说「记住 …」才会写入。
 */
const $ = (selector) => document.querySelector(selector);
const TOKEN = () => localStorage.getItem('zhi_mobile_token') || '';

async function api(path, options = {}) {
  const response = await fetch(path, {
    ...options,
    headers: {
      Authorization: `Bearer ${TOKEN()}`,
      ...(options.body ? { 'Content-Type': 'application/json' } : {}),
    },
    cache: 'no-store',
  });
  const payload = await response.json().catch(() => ({}));
  if (!response.ok) throw new Error(payload.detail || '请求失败');
  return payload;
}

function setStatus(text, tone) {
  const el = $('#memory-status');
  if (!el) return;
  el.textContent = text || '';
  el.hidden = !text;
  el.style.color = tone === 'error' ? '#b42318' : '';
}

async function reload() {
  if (!TOKEN()) { setStatus('请先登录。', 'error'); return; }
  try {
    const payload = await api('/api/memory');
    render(payload.data || []);
    setStatus('');
  } catch (error) {
    setStatus(error.message, 'error');
  }
}

function render(items) {
  const list = $('#memory-list');
  if (!list) return;
  list.replaceChildren();

  if (!items.length) {
    const empty = document.createElement('p');
    empty.className = 'ls-empty';
    empty.textContent = '还没有记忆。在对话里说「记住 …」,或在上方直接添加。';
    list.appendChild(empty);
    return;
  }

  items.forEach((item) => {
    const row = document.createElement('div');
    row.className = 'ls-row';
    const title = document.createElement('div');
    title.className = 'ls-title';
    title.textContent = item.content;
    const meta = document.createElement('small');
    meta.textContent = `${item.source === 'manual' ? '手动添加' : '对话里说的'} · ${(item.created_at || '').slice(0, 10)}`;
    title.appendChild(meta);

    const remove = document.createElement('button');
    remove.className = 'ls-tag';
    remove.textContent = '删除';
    remove.onclick = async () => {
      if (!confirm('删除这条记忆?')) return;
      try {
        await api(`/api/memory/${item.id}`, { method: 'DELETE' });
        await reload();
      } catch (error) {
        setStatus(error.message, 'error');
      }
    };
    row.append(title, remove);
    list.appendChild(row);
  });
}

async function add() {
  const input = $('#memory-input');
  const content = input.value.trim();
  if (content.length < 2) { setStatus('至少写两个字。', 'error'); return; }
  try {
    const result = await api('/api/memory', {
      method: 'POST',
      body: JSON.stringify({ content }),
    });
    input.value = '';
    setStatus(result.message || '已记住');
    await reload();
  } catch (error) {
    setStatus(error.message, 'error');
  }
}

function open() {
  const sheet = $('#memory-sheet');
  if (!sheet) return;
  // 记忆面板是普通 div,盖不住顶层(top layer)的原生 dialog,
  // 所以先把打开着的对话框关掉,再显示面板。
  document.querySelectorAll('dialog[open]').forEach((dialog) => dialog.close());
  sheet.hidden = false;
  reload();
}

function bind() {
  const trigger = $('#memory-open');
  if (trigger) trigger.onclick = open;
  const close = $('#memory-close');
  if (close) close.onclick = () => { $('#memory-sheet').hidden = true; };
  const addButton = $('#memory-add');
  if (addButton) addButton.onclick = add;
  const input = $('#memory-input');
  if (input) input.onkeydown = (event) => { if (event.key === 'Enter') add(); };
}

if (document.readyState === 'loading') {
  document.addEventListener('DOMContentLoaded', bind);
} else {
  bind();
}
