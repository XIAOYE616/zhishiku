const api = require('../../utils/api');
const { getBaseUrl } = require('../../utils/config');
const { markdownNodes } = require('../../utils/markdown');
function present(message, sources = []) {
  return { ...message, key: message.id ? `m${message.id}` : message.key, sources, sourcesOpen: false, nodes: message.role === 'assistant' ? markdownNodes(message.content) : [] };
}
Page({
  data: { messages: [], conversations: [], draft: '', canSend: false, title: '新的对话', sending: false, error: '', retryMessage: '', toolsOpen: false, historyOpen: false, deep: false, web: false, keyboardHeight: 0, anchor: 0, scrollTarget: '' },
  onShow() {
    this.visible = true;
    this.epoch = (this.epoch || 0) + 1;
    this.setData({ keyboardHeight: 0 });
    if (!api.requireLogin()) return;
    const userid = wx.getStorageSync('userid');
    if (userid !== this.userid) {
      this.userid = userid;
      this.setData({ messages: [], draft: '', canSend: false, error: '', retryMessage: '', title: '新的对话' });
    }
    this.refresh().catch(error => { if (this.visible) this.setData({ error: error.message }); });
  },
  onHide() {
    this.visible = false; this.epoch++;
    if (this.stream) this.stream.abort();
    clearTimeout(this.renderTimer);
    this.setData({ sending: false, toolsOpen: false, historyOpen: false, keyboardHeight: 0 });
  },
  onUnload() { this.onHide(); },
  noop() {},
  async refresh() {
    const epoch = this.epoch;
    const result = await api.request('/api/conversations');
    if (epoch !== this.epoch || !this.visible) return;
    const conversations = (result.data || []).map(item => ({ ...item, dateLabel: item.created_at.replace('T', ' ').slice(0, 16) }));
    this.setData({ conversations });
    const id = getApp().globalData.conversationId;
    if (id && conversations.some(c => c.id === id)) {
      this.setData({ title: conversations.find(c => c.id === id).title });
      await this.loadMessages(id, epoch);
    } else {
      getApp().globalData.conversationId = null;
      this.setData({ messages: [], title: '新的对话', error: '', retryMessage: '' });
    }
  },
  async loadMessages(id, epoch = this.epoch) {
    const result = await api.request(`/api/conversations/${id}/messages`);
    if (epoch !== this.epoch || getApp().globalData.conversationId !== id) return;
    const sources = wx.getStorageSync(this.sourceKey(id)) || {};
    const messages = (result.data || []).map(item => present(item, sources[item.id] || []));
    const last = messages[messages.length - 1];
    this.setData({ messages, retryMessage: last && last.role === 'user' ? last.content : '', error: last && last.role === 'user' ? '上次回答未完成，可以重试。' : '' });
    this.scrollBottom();
  },
  sourceKey(id) { return `sources:${getBaseUrl()}:${wx.getStorageSync('userid')}:${id}`; },
  onDraft(e) { this.setData({ draft: e.detail.value, canSend: !!e.detail.value.trim() }); },
  keyboardChange(e) { this.setData({ keyboardHeight: e.detail.height || 0 }); this.scrollBottom(); },
  scrollBottom() {
    const anchor = this.data.anchor + 1;
    this.setData({ anchor, scrollTarget: `bottom-${anchor}` });
  },
  closeSheets() { this.setData({ toolsOpen: false, historyOpen: false }); },
  openTools() { wx.hideKeyboard(); this.setData({ toolsOpen: true, historyOpen: false }); },
  async openHistory() {
    if (!api.requireLogin()) return;
    wx.hideKeyboard(); this.setData({ historyOpen: true, toolsOpen: false });
    try { await this.refresh(); } catch (error) { this.setData({ error: error.message }); }
  },
  toggleDeep() { this.setData({ deep: !this.data.deep }); },
  toggleWeb() { this.setData({ web: !this.data.web }); },
  goKnowledge() { this.closeSheets(); wx.switchTab({ url: '/pages/knowledge/index' }); },
  newConversation() {
    if (this.data.sending) return;
    this.epoch++;
    getApp().globalData.conversationId = null;
    this.setData({ messages: [], title: '新的对话', draft: '', canSend: false, error: '', retryMessage: '', historyOpen: false });
  },
  async selectConversation(e) {
    if (this.data.sending) return;
    const id = Number(e.currentTarget.dataset.id);
    this.epoch++; getApp().globalData.conversationId = id;
    this.setData({ title: e.currentTarget.dataset.title, historyOpen: false, error: '', draft: '', canSend: false });
    try { await this.loadMessages(id); } catch (error) { this.setData({ error: error.message }); }
  },
  deleteConversation(e) {
    const id = Number(e.currentTarget.dataset.id);
    wx.showModal({ title: '删除会话', content: '这会删除该会话及其消息。', success: async result => {
      if (!result.confirm) return;
      try {
        await api.request(`/api/conversations/${id}`, { method: 'DELETE' });
        wx.removeStorageSync(this.sourceKey(id));
        if (getApp().globalData.conversationId === id) this.newConversation();
        await this.refresh();
      } catch (error) { this.setData({ error: error.message }); }
    } });
  },
  toggleSources(e) {
    const index = Number(e.currentTarget.dataset.index);
    this.setData({ [`messages[${index}].sourcesOpen`]: !this.data.messages[index].sourcesOpen });
  },
  copyMessage(e) { wx.setClipboardData({ data: this.data.messages[Number(e.currentTarget.dataset.index)].content }); },
  stop() { if (this.stream) this.stream.abort(); },
  send() {
    const message = this.data.draft.trim();
    if (!message || this.data.sending || !api.requireLogin()) return;
    // Do not silently add a new question while the previous answer is unresolved.
    if (this.data.retryMessage) return wx.showToast({ title: '请先重试上条回答或新建会话', icon: 'none' });
    this.run(message, false);
  },
  retry() { if (!this.data.sending && this.data.retryMessage && api.requireLogin()) this.run(this.data.retryMessage, true); },
  async run(message, retry) {
    const epoch = this.epoch;
    this.setData({ sending: true, error: '', toolsOpen: false, historyOpen: false });
    let id = getApp().globalData.conversationId;
    let index = -1, sources = [], regenerate = false;
    try {
      if (!id) {
        const result = await api.request('/api/conversations', { method: 'POST', data: { title: message.slice(0, 40) } });
        if (epoch !== this.epoch) return;
        id = result.data.id; getApp().globalData.conversationId = id;
        this.setData({ title: result.data.title });
      }
      if (retry) {
        // Reconcile persisted messages before retrying an interrupted HTTP request.
        // A user message may have been committed even when the phone lost the response.
        const result = await api.request(`/api/conversations/${id}/messages`);
        if (epoch !== this.epoch) return;
        const history = result.data || [];
        const last = history[history.length - 1];
        if (last && last.role === 'assistant' && history.length >= 2 && history[history.length - 2].content === message) {
          await this.loadMessages(id, epoch); return;
        }
        regenerate = !!(last && last.role === 'user' && last.content === message);
        const sourceMap = wx.getStorageSync(this.sourceKey(id)) || {};
        this.setData({ messages: history.map(item => present(item, sourceMap[item.id] || [])) });
      }
      if (epoch !== this.epoch) return;
      const messages = this.data.messages.slice();
      if (!regenerate) messages.push(present({ role: 'user', content: message, key: `u${Date.now()}` }));
      index = messages.length;
      messages.push(present({ role: 'assistant', content: '', pending: true, key: `a${Date.now()}` }));
      this.setData({ messages, draft: '', canSend: false, retryMessage: message });
      this.scrollBottom();
      const options = { conversation_id: id, mode: this.data.deep ? 'deep' : 'normal', use_web: this.data.web, use_graph: false, doc_mode: false };
      if (!regenerate) options.message = message;
      let pendingText = '';
      const render = () => {
        this.renderTimer = null;
        if (epoch !== this.epoch) return;
        this.setData({ [`messages[${index}].content`]: pendingText, [`messages[${index}].nodes`]: markdownNodes(pendingText) });
        this.scrollBottom();
      };
      this.stream = api.streamChat(regenerate ? '/api/chat/regenerate' : '/api/chat/stream', options, {
        onText: text => { pendingText = text; if (!this.renderTimer && epoch === this.epoch) this.renderTimer = setTimeout(render, 80); },
        onSources: value => {
          sources = value;
          if (epoch === this.epoch) this.setData({ [`messages[${index}].sources`]: value });
        }
      });
      await this.stream.promise;
      clearTimeout(this.renderTimer); render();
      if (epoch !== this.epoch) return;
      this.setData({ retryMessage: '', [`messages[${index}].pending`]: false });
      // History is saved before the server ends the response. Persist citation metadata
      // locally because the existing message table stores only role and text.
      try {
        const result = await api.request(`/api/conversations/${id}/messages`);
        if (epoch !== this.epoch) return;
        const last = (result.data || []).slice(-1)[0];
        if (last && last.role === 'assistant' && last.content === pendingText) {
          const map = wx.getStorageSync(this.sourceKey(id)) || {};
          map[last.id] = sources;
          const keys = Object.keys(map);
          keys.slice(0, Math.max(0, keys.length - 30)).forEach(key => delete map[key]);
          wx.setStorageSync(this.sourceKey(id), map);
        }
      } catch (_) { /* A history refresh failure must not discard a completed answer. */ }
    } catch (error) {
      if (epoch === this.epoch) {
        clearTimeout(this.renderTimer); this.renderTimer = null;
        this.setData({ error: error.message, retryMessage: error.status === 401 ? '' : message });
        if (index >= 0) this.setData({ [`messages[${index}].pending`]: false });
        this.scrollBottom();
      }
    } finally {
      if (epoch === this.epoch) { this.stream = null; this.setData({ sending: false }); }
    }
  }
});
