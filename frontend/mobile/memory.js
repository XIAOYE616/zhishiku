/* 手机端「我的记忆」:查看、添加、删除用户明确要求记住的内容。
 *
 * 记忆不会自动抽取 —— 只有在这里添加,或在对话里说「记住 …」才会写入。
 */
const $ = (selector) => document.querySelector(selector);
const TOKEN = () => localStorage.getItem('zhi_mobile_token') || '';
let editing=null;

async function api(path, options = {}) {
  const token=TOKEN();
  const response = await fetch(path, {
    ...options,
    headers: {
      Authorization: `Bearer ${token}`,
      ...(options.body ? { 'Content-Type': 'application/json' } : {}),
    },
    cache: 'no-store',
  });
  const payload = await response.json().catch(() => ({}));
  if(token!==TOKEN())throw new Error('账号已切换，请重试');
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
    const edit=document.createElement('button');edit.className='ls-tag';edit.textContent='更新';
    edit.onclick=()=>{editing=item;$('#memory-input').value=item.content;$('#memory-add').textContent='保存新版本';$('#memory-input').focus();};
    row.append(title, edit, remove);
    list.appendChild(row);
  });
}

async function add() {
  const input = $('#memory-input');
  const content = input.value;
  if (content.trim().length < 2) { setStatus('至少写两个字。', 'error'); return; }
  try {
    const result = await api(editing?`/api/memory/${editing.id}/replace`:'/api/memory', {
      method: 'POST',
      body: JSON.stringify(editing?{content,base_hash:editing.content_hash}:{ content, protected: Boolean($('#memory-mode')?.checked) }),
    });
    input.value = '';
    editing=null;$('#memory-add').textContent='记住';
    setStatus(result.message || '已记住');
    await reload();
  } catch (error) {
    setStatus(error.message, 'error');
  }
}
window.addEventListener('zhi-mobile-account',()=>{editing=null;$('#memory-list').replaceChildren();$('#memory-input').value='';$('#memory-add').textContent='记住';$('#memory-sheet').hidden=true;});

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
  if (input) input.onkeydown = (event) => { if (event.key === 'Enter' && (event.ctrlKey || event.metaKey)) { event.preventDefault(); add(); } };
}

if (document.readyState === 'loading') {
  document.addEventListener('DOMContentLoaded', bind);
} else {
  bind();
}
