// Generate rich-text nodes, never raw HTML. Model text cannot inject tags or handlers.
function text(value) { return { type: 'text', text: value }; }
function inline(value) {
  const nodes = [], pattern = /(\*\*([^*]+)\*\*|`([^`]+)`|\[([^\]]+)\]\((https?:\/\/[^\s)]+)\))/g;
  let start = 0, match;
  while ((match = pattern.exec(value))) {
    if (match.index > start) nodes.push(text(value.slice(start, match.index)));
    if (match[2]) nodes.push({ name: 'strong', children: [text(match[2])] });
    else if (match[3]) nodes.push({ name: 'code', attrs: { style: 'background:#eeeef2;padding:2px 5px;border-radius:5px;font-family:monospace' }, children: [text(match[3])] });
    else nodes.push({ name: 'span', attrs: { style: 'color:#537588' }, children: [text(`${match[4]} (${match[5]})`)] });
    start = pattern.lastIndex;
  }
  if (start < value.length) nodes.push(text(value.slice(start)));
  return nodes;
}
function markdownNodes(markdown) {
  const lines = String(markdown || '').replace(/\r\n/g, '\n').split('\n'), nodes = [];
  let code = null, language = '';
  function add(name, value, style = '') { nodes.push({ name, attrs: { style }, children: inline(value) }); }
  function flushCode() {
    nodes.push({ name: 'div', attrs: { style: 'background:#f0f0f4;padding:12px;border-radius:12px;margin:10px 0;overflow-wrap:anywhere;' }, children: [
      ...(language ? [{ name: 'div', attrs: { style: 'color:#888;font-size:11px;margin-bottom:8px' }, children: [text(language)] }] : []),
      { name: 'pre', attrs: { style: 'white-space:pre-wrap;font-family:monospace;font-size:13px;margin:0;' }, children: [text(code.join('\n'))] }
    ] });
    code = null;
  }
  for (const line of lines) {
    if (/^\s*```/.test(line)) { if (code) flushCode(); else { code = []; language = line.trim().slice(3); } continue; }
    if (code) { code.push(line); continue; }
    if (!line.trim()) { add('div', '', 'height:8px'); continue; }
    const heading = line.match(/^(#{1,6})\s+(.+)$/);
    if (heading) { add('div', heading[2], `font-weight:650;font-size:${heading[1].length === 1 ? 22 : 18}px;margin:16px 0 8px`); continue; }
    if (/^\s*[-*]\s+/.test(line)) { add('div', '• ' + line.replace(/^\s*[-*]\s+/, ''), 'margin:5px 0'); continue; }
    if (/^\s*\d+\.\s+/.test(line)) { add('div', line.trim(), 'margin:5px 0'); continue; }
    if (/^>\s?/.test(line)) { add('div', line.replace(/^>\s?/, ''), 'border-left:3px solid #ddd;padding-left:10px;color:#777;margin:8px 0'); continue; }
    add('div', line, 'min-height:1.5em;white-space:pre-wrap;overflow-wrap:anywhere');
  }
  if (code) flushCode();
  return nodes;
}
module.exports = { markdownNodes };
