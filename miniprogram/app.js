App({
  globalData: { conversationId: null },
  onLaunch() {
    const config = require('./utils/config');
    config.getBaseUrl();
  }
});
