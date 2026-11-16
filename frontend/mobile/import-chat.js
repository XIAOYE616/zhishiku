/* 手机端「导入聊天记录」:选本机文件 -> 上传解析 -> 提示轮数并刷新列表。
 *
 * 独立模块,不改 app.js 的上传/列表逻辑;成功后模拟点击「刷新」按钮复用现有渲染。
 */
const $ = (selector) => document.querySelector(selector);

function setStatus(text, tone) {
  const el = $('#import-status');
  if (!el) return;
  el.textContent = text || '';
  el.hidden = !text;
  el.style.color = tone === 'error' ? '#b42318' : '';
}

async function upload(file) {
  const token = localStorage.getItem('zhi_mobile_token') || '';
  if (!token) { setStatus('请先登录。', 'error'); return; }
  if (!file) return;
  if (file.size > (window.ZhiUploadLimit||50 * 1024 * 1024)) { setStatus('聊天记录文件不能超过 50MB。', 'error'); return; }

  const button = $('#import-chat');
  button.disabled = true;
  setStatus(`正在导入 ${file.name} …`);

  const body = new FormData();
  body.append('file', file, file.name);
  body.append('source', '豆包');

  try {
    const response = await fetch('/api/knowledge/import/chat', {
      method: 'POST',
      headers: { Authorization: `Bearer ${token}` },
      body,
    });
    const payload = await response.json().catch(() => ({}));
    if (response.status === 401) { setStatus('登录已过期,请重新登录。', 'error'); return; }
    if (!response.ok) {
      setStatus(payload.detail || '导入失败,请检查文件格式。', 'error');
      return;
    }
    if (payload.status === 'duplicate') {
      setStatus('这份聊天记录已经在知识库里了。');
    } else {
      const turns = payload.turns || 0;
      setStatus(`已导入 ${payload.conversations || 1} 份会话、${turns} 轮对话,正在后台切分入库。`);
    }
    const refresh = $('#documents-refresh');
    if (refresh) refresh.click();
  } catch (error) {
    setStatus('无法连接电脑服务,请确认同一 Wi-Fi 且服务在线。', 'error');
  } finally {
    button.disabled = false;
  }
}

function bind() {
  const trigger = $('#import-chat');
  const input = $('#chat-file');
  if (!trigger || !input) return;
  trigger.onclick = () => input.click();
  input.onchange = () => {
    const file = input.files && input.files[0];
    input.value = '';
    upload(file);
  };
}

if (document.readyState === 'loading') {
  document.addEventListener('DOMContentLoaded', bind);
} else {
  bind();
}
