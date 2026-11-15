const api = require('../../utils/api');
const { getBaseUrl } = require('../../utils/config');
const STAGES = { queued: '等待处理', processing: '正在处理', completed: '已入库', failed: '处理失败', parsing: '解析资料', extracting: '提取文本', embedding: '向量化', graph: '构建知识关系' };
Page({
  data: { documents: [], loading: false, uploading: false, uploadProgress: 0, uploadName: '', error: '' },
  onShow() {
    this.visible = true;
    if (!api.requireLogin()) return;
    const userid = wx.getStorageSync('userid');
    if (userid !== this.userid) { this.userid = userid; this.setData({ documents: [], error: '' }); }
    this.refreshManually();
  },
  onHide() { this.visible = false; clearTimeout(this.pollTimer); },
  onUnload() { this.onHide(); },
  onPullDownRefresh() { this.refreshManually().finally(() => wx.stopPullDownRefresh()); },
  taskKey() { return `knowledge_tasks:${getBaseUrl()}:${wx.getStorageSync('userid')}`; },
  async refreshManually() {
    if (!api.token() || this.data.loading) return;
    const userid = wx.getStorageSync('userid');
    this.setData({ loading: true });
    try {
      const result = await api.request('/api/knowledge/documents');
      if (userid !== wx.getStorageSync('userid')) return;
      const tasks = wx.getStorageSync(this.taskKey()) || {};
      const documents = (result.data || []).map(item => ({ ...item, task: tasks[item.id] || null, processing: tasks[item.id] && ['queued', 'processing'].includes(tasks[item.id].status) }));
      Object.keys(tasks).filter(id => !documents.some(doc => String(doc.id) === id)).forEach(id => delete tasks[id]);
      wx.setStorageSync(this.taskKey(), tasks);
      this.setData({ documents, error: '', loading: false });
      await this.poll();
    } catch (error) { this.setData({ error: error.message }); }
    finally { this.setData({ loading: false }); }
  },
  async poll() {
    clearTimeout(this.pollTimer);
    if (!this.visible || !api.token()) return;
    const userid = wx.getStorageSync('userid');
    const tasks = wx.getStorageSync(this.taskKey()) || {};
    let completed = false;
    for (const documentId of Object.keys(tasks)) {
      const previous = tasks[documentId];
      if (!['queued', 'processing'].includes(previous.status)) continue;
      try {
        const task = await api.request(`/api/knowledge/tasks/${previous.task_id}`);
        if (userid !== wx.getStorageSync('userid') || !this.visible) return;
        task.label = task.status === 'processing' ? (STAGES[task.stage] || task.stage || '正在处理') : (STAGES[task.status] || task.status);
        tasks[documentId] = task;
        if (task.status === 'completed') completed = true;
      } catch (error) {
        if (error.status === 401) return;
        if (error.status === 404) delete tasks[documentId];
        this.setData({ error: error.message });
      }
    }
    wx.setStorageSync(this.taskKey(), tasks);
    this.setData({ documents: this.data.documents.map(item => ({ ...item, task: tasks[item.id] || null, processing: tasks[item.id] && ['queued', 'processing'].includes(tasks[item.id].status) })) });
    if (completed) { await this.refreshManually(); }
    if (Object.values(tasks).some(task => ['queued', 'processing'].includes(task.status))) this.pollTimer = setTimeout(() => this.poll(), 2500);
  },
  chooseUpload() {
    if (this.data.uploading || !api.requireLogin()) return;
    wx.showActionSheet({ itemList: ['从微信聊天选择文档', '选择图片'], success: result => {
      if (result.tapIndex === 0) wx.chooseMessageFile({ count: 1, type: 'file', extension: ['txt', 'pdf', 'docx'], success: selected => this.upload(selected.tempFiles[0]), fail: error => this.selectionError(error) });
      else wx.chooseMedia({ count: 1, mediaType: ['image'], sourceType: ['album', 'camera'], success: selected => {
        const file = selected.tempFiles[0];
        const extension = (file.tempFilePath.match(/\.(png|jpe?g)$/i) || [])[1];
        if (!extension) return this.setData({ error: '请选择 JPG 或 PNG 图片' });
        this.upload({ path: file.tempFilePath, size: file.size, name: `图片-${Date.now()}.${extension.toLowerCase()}` });
      }, fail: error => this.selectionError(error) });
    } });
  },
  selectionError(error) { if (!/cancel/i.test(error.errMsg || '')) this.setData({ error: '无法选择文件，请检查微信权限后重试' }); },
  async upload(file) {
    if (this.data.uploading) return;
    if (!file || !/\.(txt|pdf|docx|png|jpe?g)$/i.test(file.name || '')) return this.setData({ error: '请选择 TXT、PDF、DOCX 或 JPG、PNG 文件' });
    if (!file.size || file.size > 10 * 1024 * 1024) return this.setData({ error: '文件不能为空，也不能超过 10MB' });
    const userid = wx.getStorageSync('userid');
    this.setData({ uploading: true, uploadProgress: 0, uploadName: file.name, error: '' });
    try {
      const result = await api.uploadFile(file, progress => this.setData({ uploadProgress: progress }));
      if (userid !== wx.getStorageSync('userid')) return;
      if (result.task_id) {
        const tasks = wx.getStorageSync(this.taskKey()) || {};
        tasks[result.document_id] = { task_id: result.task_id, status: 'queued', progress: 0, label: '等待处理' };
        wx.setStorageSync(this.taskKey(), tasks);
      }
      wx.showToast({ title: result.status === 'duplicate' ? '资料已存在' : '上传成功', icon: 'success' });
      await this.refreshManually();
    } catch (error) { this.setData({ error: error.message }); }
    finally { this.setData({ uploading: false }); }
  },
  deleteDocument(e) {
    const id = Number(e.currentTarget.dataset.id);
    wx.showModal({ title: '删除资料', content: '资料及其知识片段将从知识库中移除。', success: async result => {
      if (!result.confirm) return;
      try {
        await api.request(`/api/knowledge/documents/${id}`, { method: 'DELETE' });
        const tasks = wx.getStorageSync(this.taskKey()) || {}; delete tasks[id]; wx.setStorageSync(this.taskKey(), tasks);
        await this.refreshManually();
      } catch (error) { this.setData({ error: error.message }); }
    } });
  }
});
