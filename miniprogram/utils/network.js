function describeNetworkError(error, url) {
  const detail = String(error && error.errMsg || '').slice(0, 240);
  if (/abort/i.test(detail)) return '回答已停止';
  let hint;
  if (/domain|合法域名|not.*allow|permission denied/i.test(detail)) hint = '微信限制了此请求。请在手机小程序右上角“…”中开启开发调试，再重新进入。';
  else if (/ssl|certificate|tls|https/i.test(detail)) hint = '微信拒绝了连接协议或证书。局域网演示请开启开发调试后重新进入。';
  else if (/timeout/i.test(detail)) hint = '连接超时。请确认服务器地址正确，手机与电脑连接同一网络。';
  else hint = '无法连接服务器。若手机浏览器能打开同一地址，请检查微信调试模式和小程序中的服务器地址。';
  return `${hint}\n连接地址：${url}${detail ? '\n微信错误：' + detail : ''}`;
}
module.exports = { describeNetworkError };
