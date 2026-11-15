const { getBaseUrl } = require('./config');
const { Utf8Decoder } = require('./utf8');
const { describeNetworkError } = require('./network');
function token() { return wx.getStorageSync('access_token'); }
function clearSession() {
  wx.removeStorageSync('access_token'); wx.removeStorageSync('userid');
  getApp().globalData.conversationId = null;
}
function expireSession() {
  clearSession();
  const pages = getCurrentPages();
  if (!pages.length || pages[pages.length - 1].route !== 'pages/login/index') {
    wx.navigateTo({ url: '/pages/login/index' });
  }
}
function requireLogin() {
  if (token()) return true;
  const pages = getCurrentPages();
  if (!pages.length || pages[pages.length - 1].route !== 'pages/login/index') wx.navigateTo({ url: '/pages/login/index' });
  return false;
}
function headers(auth = true) {
  return auth ? { Authorization: `Bearer ${token() || ''}` } : {};
}
function parseData(data) {
  try {
    if (data instanceof ArrayBuffer) data = new Utf8Decoder().decode(data, true);
    return typeof data === 'string' ? JSON.parse(data) : data;
  } catch (_) { return null; }
}
function responseError(response) {
  if (response.statusCode === 401) expireSession();
  const data = parseData(response.data);
  const detail = data && data.detail;
  const message = response.statusCode === 401 ? '登录已过期，请重新登录' :
    (typeof detail === 'string' ? detail : response.statusCode === 422 ? '填写的信息不符合要求' : `请求失败（${response.statusCode}）`);
  const error = new Error(message); error.status = response.statusCode; return error;
}
function networkError(error) {
  return new Error(describeNetworkError(error, getBaseUrl()));
}
function request(path, { method = 'GET', data, auth = true, timeout = 30000 } = {}) {
  return new Promise((resolve, reject) => wx.request({
    url: getBaseUrl() + path, method, data, timeout,
    header: { 'Content-Type': 'application/json', ...headers(auth) },
    success: response => {
      if (response.statusCode < 200 || response.statusCode >= 300) return reject(responseError(response));
      resolve(parseData(response.data));
    }, fail: error => reject(networkError(error))
  }));
}
function decodeSources(header = {}) {
  const key = Object.keys(header).find(k => k.toLowerCase() === 'x-knowledge-sources');
  if (!key) return [];
  try {
    let encoded = header[key].replace(/-/g, '+').replace(/_/g, '/');
    while (encoded.length % 4) encoded += '=';
    const sources = JSON.parse(new Utf8Decoder().decode(wx.base64ToArrayBuffer(encoded), true));
    return Array.isArray(sources) ? sources : [];
  } catch (_) { return []; }
}
function streamChat(path, data, { onText = () => {}, onSources = () => {} } = {}) {
  const decoder = new Utf8Decoder();
  let task, status = 0, receivedChunks = false, pending = [], text = '', stopped = false;
  function emit(buffer, final = false) {
    text += decoder.decode(buffer, final);
    onText(text);
  }
  const promise = new Promise((resolve, reject) => {
    task = wx.request({
      url: getBaseUrl() + path, method: 'POST', data, timeout: 120000,
      header: { 'Content-Type': 'application/json', ...headers() },
      responseType: 'arraybuffer', enableChunked: true,
      success: response => {
        if (stopped) return reject(new Error('回答已停止'));
        status = response.statusCode;
        if (status < 200 || status >= 300) return reject(responseError(response));
        onSources(decodeSources(response.header));
        pending.forEach(buffer => emit(buffer)); pending = [];
        if (!receivedChunks) {
          if (typeof response.data === 'string') { text = response.data; onText(text); }
          else emit(response.data);
        }
        emit(undefined, true);
        if (!text.trim()) return reject(new Error('服务没有返回回答，请重试'));
        resolve(text);
      }, fail: error => reject(networkError(error))
    });
    if (task.onHeadersReceived) task.onHeadersReceived(response => {
      status = response.statusCode;
      if (status >= 200 && status < 300) {
        onSources(decodeSources(response.header));
        pending.forEach(buffer => emit(buffer)); pending = [];
      }
    });
    if (task.onChunkReceived) task.onChunkReceived(response => {
      if (stopped) return;
      receivedChunks = true;
      if (status >= 200 && status < 300) emit(response.data);
      else if (!status) pending.push(response.data);
    });
  });
  return { promise, abort() { stopped = true; task.abort(); } };
}
function uploadFile(file, onProgress = () => {}) {
  return new Promise((resolve, reject) => {
    const task = wx.uploadFile({
      url: getBaseUrl() + '/api/knowledge/upload', filePath: file.path, name: 'file',
      header: headers(), timeout: 120000,
      // Keep original filename: wx.uploadFile uses the temporary path's name by default.
      formData: { filename: file.name },
      success: response => {
        if (response.statusCode < 200 || response.statusCode >= 300) return reject(responseError(response));
        const data = parseData(response.data);
        if (!data) return reject(new Error('上传结果无法读取'));
        resolve(data);
      }, fail: error => reject(networkError(error))
    });
    task.onProgressUpdate(event => onProgress(event.progress));
  });
}
module.exports = { token, requireLogin, clearSession, request, streamChat, uploadFile, decodeSources };
