const api = require('../../utils/api');
Page({
  data: { userid: '', password: '', register: false, busy: false, error: '' },
  onUser(e) { this.setData({ userid: e.detail.value }); },
  onPassword(e) { this.setData({ password: e.detail.value }); },
  toggle() { this.setData({ register: !this.data.register, error: '' }); },
  openSettings() { wx.switchTab({ url: '/pages/profile/index' }); },
  async submit() {
    if (this.data.busy) return;
    const userid = Number(this.data.userid), password = this.data.password;
    if (!/^\d+$/.test(this.data.userid) || userid < 1 || userid > 2147483647) return this.setData({ error: '请输入 1–2147483647 之间的数字账号' });
    if (!password || encodeURIComponent(password).replace(/%[a-f\d]{2}/gi, '.').length > 72) return this.setData({ error: '密码不能为空，长度不能超过 72 字节（中文字符占多个字节）' });
    this.setData({ busy: true, error: '' });
    try {
      if (this.data.register) {
        await api.request('/api/user/register', { method: 'POST', auth: false, data: { userid, password } });
        this.setData({ register: false });
      }
      const result = await api.request('/api/user/login', { method: 'POST', auth: false, data: { userid, password } });
      wx.setStorageSync('access_token', result.access_token);
      wx.setStorageSync('userid', userid);
      getApp().globalData.conversationId = null;
      this.setData({ password: '' });
      wx.switchTab({ url: '/pages/chat/index' });
    } catch (error) { this.setData({ error: error.message }); }
    finally { this.setData({ busy: false }); }
  }
});
