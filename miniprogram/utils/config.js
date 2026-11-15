const DEFAULT_BASE_URL = 'http://127.0.0.1:8002';
const demoConfig = require('../demo.config');
function normalizeBaseUrl(value) {
  const url = String(value || '').trim().replace(/\/+$/, '');
  if (!/^https?:\/\/[a-z0-9.-]+(?::\d{1,5})?$/i.test(url)) {
    throw new Error('请输入服务器地址，例如 http://192.168.1.20:8002（不要填写 /api）');
  }
  const port = url.match(/:(\d+)$/);
  if (port && (+port[1] < 1 || +port[1] > 65535)) throw new Error('端口必须在 1–65535 之间');
  return url;
}
function getBaseUrl() {
  const saved = wx.getStorageSync('api_base_url');
  const device = wx.getDeviceInfo ? wx.getDeviceInfo() : (wx.getSystemInfoSync ? wx.getSystemInfoSync() : {});
  const mobile = /^(ios|android|ohos)$/i.test(device.platform || '');
  // Loopback always means the phone itself on a real device. Repair old demo defaults.
  if (mobile && (!saved || /^https?:\/\/(127\.\d+\.\d+\.\d+|localhost)(:|\/|$)/i.test(saved))) {
    return demoConfig.lanBaseUrl || DEFAULT_BASE_URL;
  }
  return saved || DEFAULT_BASE_URL;
}
function setBaseUrl(value) {
  const url = normalizeBaseUrl(value);
  wx.setStorageSync('api_base_url', url);
  return url;
}
module.exports = { DEFAULT_BASE_URL, normalizeBaseUrl, getBaseUrl, setBaseUrl };
