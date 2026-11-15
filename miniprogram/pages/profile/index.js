const api = require('../../utils/api');
const config = require('../../utils/config');
const { describeNetworkError } = require('../../utils/network');
Page({
  data: { userid: '', baseUrl: '', error: '', status: '', checking: false },
  onShow() { this.setData({ userid: wx.getStorageSync('userid') || '', baseUrl: config.getBaseUrl() }); },
  onUrl(e) { this.setData({ baseUrl: e.detail.value, error: '', status: '' }); },
  login() { wx.navigateTo({ url: '/pages/login/index' }); },
  save() {
    try {
      const before = config.getBaseUrl();
      const after = config.setBaseUrl(this.data.baseUrl);
      if (after !== before) {
        api.clearSession();
        this.setData({ userid: '' });
      }
      this.setData({ baseUrl: after, error: '', status: '已保存' });
      wx.showToast({ title: '地址已保存', icon: 'success' });
    } catch (error) { this.setData({ error: error.message }); }
  },
  testConnection() {
    let url;
    try { url = config.normalizeBaseUrl(this.data.baseUrl); }
    catch (error) { return this.setData({ error: error.message }); }
    this.setData({ checking: true, status: '', error: '' });
    wx.request({
      url: url + '/api/user/me', timeout: 5000,
      success: response => this.setData({ status: response.statusCode === 200 || response.statusCode === 401 ? '服务已连接，可以保存地址后登录' : `服务器返回 ${response.statusCode}，请确认是智识库服务` }),
      fail: error => this.setData({ error: describeNetworkError(error, url) }),
      complete: () => this.setData({ checking: false })
    });
  },
  logout() {
    wx.showModal({ title: '退出登录', content: '会话和资料仍会保存在服务器。', success: result => {
      if (result.confirm) { api.clearSession(); this.setData({ userid: '' }); }
    } });
  }
});
