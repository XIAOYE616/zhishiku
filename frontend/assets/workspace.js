import { createNoteEditor, moveBlock, reorderBlock } from './editor/workspace-editor.js'

const app = window.ZhiApp
const $ = selector => document.querySelector(selector)
const paths = {
  compose:'M12 4H5a2 2 0 0 0-2 2v13h13a2 2 0 0 0 2-2v-7M9 15l1-4L19 2l3 3-9 9-4 1Z',
  search:'M21 21l-5-5M18 10a8 8 0 1 1-16 0 8 8 0 0 1 16 0Z',
  library:'M4 3h5v18H4zM10 3h5v18h-5zM16 5l4-1 4 16-4 1z',
  plus:'M12 5v14M5 12h14', page:'M14 3H5v18h14V8l-5-5Zm0 0v5h5M8 12h8M8 16h6',
  chevron:'m9 5 7 7-7 7', archive:'M3 4h18v4H3zM5 8v13h14V8M9 12h6',
  grid:'M3 3h7v7H3zM14 3h7v7h-7zM3 14h7v7H3zM14 14h7v7h-7z',
  more:'M5 12h.01M12 12h.01M19 12h.01', menu:'M4 6h16M4 12h16M4 18h16',
  panel:'M3 4h18v16H3zM15 4v16', chat:'M4 4h16v13H9l-5 4V4Z',
  spark:'M12 3c.6 5.4 3.6 8.4 9 9-5.4.6-8.4 3.6-9 9-.6-5.4-3.6-8.4-9-9 5.4-.6 8.4-3.6 9-9Z',
  star:'m12 3 2.8 5.7 6.3.9-4.5 4.4 1 6.2-5.6-2.9-5.6 2.9 1-6.2L1.9 9.6l6.3-.9L12 3Z',
  link:'m10 13 4-4M8 15l-2 2a3 3 0 0 1-4-4l5-5a3 3 0 0 1 4 0M16 9l2-2a3 3 0 0 0-4-4l-5 5a3 3 0 0 0 0 4',
  close:'m6 6 12 12M18 6 6 18', file:'M14 3H5v18h14V8l-5-5Zm0 0v5h5',
  arrowUp:'M12 19V5m-6 6 6-6 6 6', stop:'M7 7h10v10H7z', grip:'M8 5h.01M16 5h.01M8 12h.01M16 12h.01M8 19h.01M16 19h.01',
}
function icon(name) { return `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="${paths[name] || paths.page}"/></svg>` }
function hydrate(root = document) { root.querySelectorAll('[data-icon]').forEach(el => el.innerHTML = icon(el.dataset.icon)) }
hydrate()
const el = (tag, cls, text) => { const n = document.createElement(tag); if (cls) n.className = cls; if (text !== undefined) n.textContent = text; return n }
function button(text, action, cls = 'subtle-button') { const b = el('button', cls, text); b.type = 'button'; b.addEventListener('click', () => run(action)); return b }
function run(action) { Promise.resolve().then(action).catch(error => app.toast(error.message || '操作失败，请重试')) }
async function api(path, options = {}) {
  if (!app.token()) { app.openLogin(); throw new Error('请先登录') }
  let response
  try { response = await fetch(`${app.apiBase}${path}`, { ...options, headers: { Authorization: `Bearer ${app.token()}`, 'Content-Type':'application/json', ...options.headers } }) }
  catch { throw new Error('无法连接服务器，请检查网络或确认后端已启动') }
  let payload
  try { payload = await response.json() } catch { throw new Error(`服务暂不可用（${response.status}）`) }
  if (!response.ok) {
    if (response.status === 401) { persistDraft(); app.openLogin() }
    const error = new Error(typeof payload.detail === 'string' ? payload.detail : `请求失败（${response.status}）`)
    error.status = response.status; throw error
  }
  return payload
}
const post = (path, data) => api(path, { method:'POST', body:JSON.stringify(data || {}) })

let userId = window.currentWorkspaceUser ?? null, pages = [], page = null, editor = null
let currentView = 'chat', editSerial = 0, savedSerial = 0, saving = null, saveTimer = null
let isComposing = false, isLoadingEditor = false, conflict = false, navigation = 0
let pollTimer = null, expanded = new Set(), slashIndex = 0, slashItems = [], slashRange = null
let highlightTimer = null
let draggedPage = null, hoveredBlockIndex = 0, draggedBlockIndex = null
let tabId = sessionStorage.getItem('zhi:editor-tab')
if (!tabId) { tabId=crypto.randomUUID();sessionStorage.setItem('zhi:editor-tab',tabId) }
const draftKey = id => `zhi:draft:${userId}:${id}:${tabId}`
const dirty = () => !!page && editSerial !== savedSerial
function setSaveStatus(text) { $('#note-save-status').textContent = text }
function persistDraft() {
  if (!page || !userId || !editor || !dirty()) return
  try { localStorage.setItem(draftKey(page.id), JSON.stringify({ page_id:page.id, title:$('#note-title').value, body_json:editor.getJSON(), base_revision:page.revision, updated_at:Date.now() })) }
  catch { setSaveStatus('草稿空间不足，请立即保存') }
}
function clearDraft(id) { if (userId) localStorage.removeItem(draftKey(id)) }
function markDirty() {
  if (isLoadingEditor || !page) return
  editSerial++
  persistDraft(); setSaveStatus('未保存')
  clearTimeout(saveTimer)
  if (!conflict && !isComposing) saveTimer = setTimeout(() => void saveCurrent(), 800)
}
function showSaveError(error) {
  conflict = error.status === 409
  $('#note-conflict').hidden = false
  $('#note-conflict-text').textContent = conflict ? '其他窗口已更新此页。你的本地草稿已保留，请比较版本或另存为新页。' : `${error.message}。内容已保留在本机草稿中。`
  $('#note-view-server').hidden = !conflict
  $('#note-retry-save').hidden = conflict
  setSaveStatus(conflict ? '存在版本冲突' : '保存失败 · 草稿已保留')
}
async function saveCurrent() {
  clearTimeout(saveTimer)
  if (saving) { await saving; return !dirty() }
  if (!dirty() || isComposing || conflict || !userId) return !dirty()
  const id = page.id, owner = userId, serial = editSerial
  const snapshot = { base_revision:page.revision, title:$('#note-title').value, body_json:editor.getJSON() }
  persistDraft(); setSaveStatus('正在保存…')
  saving = (async () => {
    try {
      const result = (await api(`/api/pages/${id}`, { method:'PUT', body:JSON.stringify(snapshot) })).data
      if (userId !== owner || page?.id !== id) return
      page = result; savedSerial = serial
      updatePageInTree(result); renderIndex(result.index); renderBreadcrumb()
      if (!dirty()) { clearDraft(id); setSaveStatus('已保存'); $('#note-conflict').hidden = true }
      else { persistDraft(); setSaveStatus('未保存') }
    } catch (error) {
      if (userId === owner && page?.id === id) { persistDraft(); showSaveError(error) }
    } finally { saving = null }
  })()
  await saving
  if (dirty() && !conflict && !isComposing && $('#note-conflict').hidden) saveTimer = setTimeout(() => void saveCurrent(), 800)
  return !dirty()
}
async function stashCurrent() {
  persistDraft()
  if (saving) await saving
  if (dirty() && !conflict && !isComposing) await saveCurrent()
  persistDraft()
}
function updatePageInTree(result) {
  const index = pages.findIndex(p => p.id === result.id)
  if (index >= 0) pages[index] = { ...pages[index], ...result }
  else pages.push(result)
  renderTree()
}
function setView(view) {
  currentView = view
  document.body.dataset.workspaceView = view
  for (const key of ['chat','library','note','archive']) $(`#${key}-view`).hidden = key !== view
  $('#conversation-actions').hidden = view !== 'chat'
  $('#conversation-title').hidden = view === 'note'
  $('#page-breadcrumb').hidden = view !== 'note'
  $('#note-save-status').hidden = view !== 'note'
  $('#return-chat').hidden = view === 'chat'
  $('#library-nav').classList.toggle('is-active', view === 'library')
  $('#archive-nav').classList.toggle('is-active', view === 'archive')
  if (view !== 'note') hideEditorMenus()
  if (view === 'library') $('#conversation-title').textContent = '知识库'
  if (view === 'archive') $('#conversation-title').textContent = '已归档'
  document.body.classList.remove('sidebar-open')
  renderTree()
}
async function showChat() {
  await stashCurrent(); setView('chat')
  const active = $('.history-item.active')
  $('#conversation-title').textContent = active?.textContent || '新对话'
  $('#message-input').focus()
}
function requireLogin() { if (!userId || !app.token()) { app.openLogin(); return false } return true }
function stateRow(target, text, retry) {
  target.replaceChildren(el('p','empty-state',text))
  if (retry) target.append(button('重试',retry,'text-button'))
}
async function refreshTree() {
  if (!userId) { pages = []; renderTree(); refreshScopeOptions(); return }
  const owner = userId
  try {
    const result = await api('/api/pages/tree')
    if (owner !== userId) return
    pages = result.data; renderTree(); refreshScopeOptions()
  } catch (error) { stateRow($('#page-tree'), error.message, refreshTree) }
}
function renderTree() {
  const tree = $('#page-tree'), favorites = $('#favorite-pages')
  tree.replaceChildren(); favorites.replaceChildren()
  if (!userId) { stateRow(tree,'登录后创建你的第一篇笔记'); stateRow(favorites,'收藏常用页面，随时打开'); return }
  if (!pages.length) tree.append(button('创建第一篇笔记',() => newPage(),'text-button'))
  const byParent = new Map()
  const ids = new Set(pages.map(p => p.id))
  pages.slice().sort((a,b) => a.sort_order - b.sort_order).forEach(p => {
    const key = ids.has(p.parent_id) ? p.parent_id : null
    if (!byParent.has(key)) byParent.set(key,[])
    byParent.get(key).push(p)
  })
  const seen = new Set()
  function row(p, depth, favorite = false) {
    const item = el('div','page-row'); item.dataset.pageId = p.id
    item.classList.toggle('is-active', currentView === 'note' && page?.id === p.id)
    item.style.paddingLeft = `${7 + depth * 13}px`
    const children = byParent.get(p.id) || []
    const toggle = button('',() => { expanded.has(p.id) ? expanded.delete(p.id) : expanded.add(p.id); renderTree() },'page-expand')
    toggle.innerHTML = children.length && !favorite ? icon('chevron') : ''
    toggle.setAttribute('aria-label','展开子页面'); toggle.setAttribute('aria-expanded',String(expanded.has(p.id)))
    toggle.disabled = !children.length || favorite
    const open = button('',() => openPage(p.id),'page-open')
    open.innerHTML = icon(favorite ? 'star' : 'page'); open.append(el('span','',p.title)); open.title = p.title
    const more = button('',async () => { await openPage(p.id); $('#note-actions').open = true },'plain-icon page-more')
    more.innerHTML = icon('more'); more.setAttribute('aria-label',`操作页面 ${p.title}`)
    item.append(toggle,open,more); item.draggable = true
    item.addEventListener('dragstart',event => { draggedPage = p.id; event.dataTransfer.setData('text/plain',p.id) })
    item.addEventListener('dragover',event => { if (draggedPage) event.preventDefault() })
    item.addEventListener('drop',event => { if (!draggedPage) return; event.preventDefault(); const id = draggedPage; draggedPage = null; run(async () => { await stashCurrent(); await post(`/api/pages/${id}/move`,{ parent_id:p.id,position:0 }); expanded.add(p.id); await refreshTree(); renderBreadcrumb() }) })
    item.addEventListener('dragend',() => draggedPage = null)
    return item
  }
  function branch(parent, depth) {
    for (const p of byParent.get(parent) || []) {
      if (seen.has(p.id)) continue
      seen.add(p.id); tree.append(row(p,depth))
      if (expanded.has(p.id)) branch(p.id,depth+1)
    }
  }
  branch(null,0)
  const starred = pages.filter(p => p.is_favorite)
  starred.forEach(p => favorites.append(row(p,0,true)))
  if (!starred.length) favorites.append(el('p','nav-empty','把常用页面放在这里'))
}
async function newPage(parentId = null, snapshot = null) {
  if (!requireLogin()) return
  await stashCurrent()
  const title=Array.from(snapshot?.title || '无标题').slice(0,255).join('')
  const result = (await post('/api/pages',{ title, parent_id:parentId, body_json:snapshot?.body_json })).data
  if (parentId) expanded.add(parentId)
  await refreshTree(); await openPage(result.id)
  $('#note-title').focus()
  return result.id
}
function renderBreadcrumb() {
  const root = $('#page-breadcrumb'); root.replaceChildren()
  if (!page) return
  const chain = [], seen = new Set(); let current = page
  while (current && !seen.has(current.id)) {
    seen.add(current.id); chain.unshift(current)
    current = pages.find(p => p.id === current.parent_id)
  }
  chain.slice(-3).forEach((p,i) => { if (i) root.append(el('span','','/')); root.append(button(p.title,() => openPage(p.id),'breadcrumb-button')) })
  $('#note-favorite').setAttribute('aria-pressed',String(page.is_favorite))
}
function renderIndex(state) {
  const labels = { queued:'等待建立索引',processing:'正在更新知识库索引',ready:'已加入知识库问答',failed:'索引失败 · 可重试' }
  $('#note-index-status').textContent = state ? labels[state.status] || state.status : '等待索引'
  if (state?.status === 'failed') $('#note-index-status').title = state.error || ''
}
async function openPage(id, blockId = null) {
  if (!requireLogin()) return
  const nav = ++navigation
  await stashCurrent()
  const result = (await api(`/api/pages/${id}`)).data
  if (nav !== navigation) return
  clearTimeout(saveTimer); clearInterval(pollTimer)
  page = result; editSerial = savedSerial = 0; conflict = false
  $('#note-title').value = result.title; $('#note-conflict').hidden = true
  isLoadingEditor = true
  // A fresh editor isolates undo history and unfinished composition per page.
  hideEditorMenus();clearTimeout(highlightTimer);isComposing=false
  if (editor) { editor.destroy();editor=null }
  setupEditor()
  editor.setEditable(true)
  editor.chain().setContent(result.body_json,{ emitUpdate:false }).command(({tr})=>{tr.setMeta('addToHistory',false);return true}).run()
  isLoadingEditor = false
  let draft = null
  try { draft = JSON.parse(localStorage.getItem(draftKey(id)) || 'null') } catch { clearDraft(id) }
  if (draft) {
    isLoadingEditor = true
    $('#note-title').value = draft.title
    editor.chain().setContent(draft.body_json,{ emitUpdate:false }).command(({tr})=>{tr.setMeta('addToHistory',false);return true}).run(); isLoadingEditor = false; editSerial++
    if (draft.base_revision !== result.revision) showSaveError({ status:409 })
    else { setSaveStatus('已恢复本机草稿'); saveTimer = setTimeout(() => void saveCurrent(),800) }
  } else setSaveStatus('已保存')
  setView('note'); renderBreadcrumb(); renderIndex(result.index)
  const indexOwner = userId
  pollTimer = setInterval(async () => {
    if (page?.id !== id || userId !== indexOwner || !app.token() || currentView !== 'note') return
    try { const data = (await api(`/api/pages/${id}`)).data; renderIndex(data.index) } catch { /* Offline drafts remain editable. */ }
  },6000)
  if (blockId) focusBlock(blockId)
}
function focusBlock(blockId) {
  const block = $('#note-editor').querySelector(`[data-block-id="${CSS.escape(blockId)}"]`)
  if (!block) { app.toast('原文块已变更，可从版本历史查看引用版本'); return }
  clearTimeout(highlightTimer)
  editor.view.dispatch(editor.state.tr.setMeta('noteHighlight',blockId))
  block.scrollIntoView({ block:'center',behavior:'smooth' })
  const instance=editor
  highlightTimer=setTimeout(() => { if (editor===instance) editor.view.dispatch(editor.state.tr.setMeta('noteHighlight',null)) },6000)
}
function setupEditor() {
  editor = createNoteEditor($('#note-editor'),() => { markDirty(); updateSlash() },selectionToolbar)
  const dom = editor.view.dom
  dom.addEventListener('compositionstart',() => { isComposing = true; clearTimeout(saveTimer) })
  dom.addEventListener('compositionend',() => { isComposing = false; markDirty() })
  dom.addEventListener('keydown',event => {
    if (event.isComposing) return
    if (!$('#slash-menu').hidden) {
      if (event.key === 'ArrowDown' || event.key === 'ArrowUp') { event.preventDefault(); slashIndex = (slashIndex + (event.key === 'ArrowDown' ? 1 : -1) + slashItems.length) % slashItems.length; renderSlash() }
      if (event.key === 'Enter' && slashItems.length) { event.preventDefault(); event.stopPropagation(); applySlash(slashItems[slashIndex]) }
      if (event.key === 'Escape') { event.preventDefault(); $('#slash-menu').hidden = true }
    }
    if ((event.metaKey || event.ctrlKey) && event.key.toLowerCase() === 's') { event.preventDefault(); void saveCurrent() }
  },true)
  dom.addEventListener('mousemove',event => {
    const block = event.target.closest('.note-prose > *')
    if (!block) return
    hoveredBlockIndex = [...dom.children].indexOf(block)
    const handle = $('#block-handle'), rect = block.getBoundingClientRect(), wrap = $('.editor-wrap').getBoundingClientRect()
    handle.hidden = false; handle.style.top = `${rect.top-wrap.top+2}px`
  })
  dom.addEventListener('dragover',event => { if (draggedBlockIndex !== null) event.preventDefault() })
  dom.addEventListener('drop',event => {
    if (draggedBlockIndex === null) return
    event.preventDefault(); event.stopPropagation()
    const block = event.target.closest('.note-prose > *'), to = [...dom.children].indexOf(block)
    if (to >= 0) reorderBlock(editor,draggedBlockIndex,to)
    draggedBlockIndex = null
  },true)
}
const commands = [
  ['段落','文本',e => e.chain().focus().setParagraph().run()],
  ['标题一','H1',e => e.chain().focus().toggleHeading({level:1}).run()],
  ['标题二','H2',e => e.chain().focus().toggleHeading({level:2}).run()],
  ['标题三','H3',e => e.chain().focus().toggleHeading({level:3}).run()],
  ['无序列表','•',e => e.chain().focus().toggleBulletList().run()],
  ['有序列表','1.',e => e.chain().focus().toggleOrderedList().run()],
  ['待办清单','☑',e => e.chain().focus().toggleTaskList().run()],
  ['引用','“',e => e.chain().focus().toggleBlockquote().run()],
  ['代码块','</>',e => e.chain().focus().toggleCodeBlock().run()],
]
function updateSlash() {
  if (!editor || isComposing || currentView !== 'note') return
  const { $from, empty } = editor.state.selection
  const text = $from.parent.textContent
  if (!empty || $from.parent.type.name !== 'paragraph' || !text.startsWith('/') || text.length > 20) { $('#slash-menu').hidden = true; return }
  slashRange = { from:$from.start(),to:$from.start()+text.length }
  slashItems = commands.filter(item => item[0].includes(text.slice(1)))
  slashIndex = 0; renderSlash()
}
function renderSlash() {
  const menu = $('#slash-menu'); menu.replaceChildren()
  if (!slashItems.length) { menu.hidden = true; return }
  slashItems.forEach((item,i) => { const b = button(item[0],() => applySlash(item),''); b.append(el('small','',item[1])); b.classList.toggle('is-active',i === slashIndex); b.addEventListener('mousedown',e => e.preventDefault()); menu.append(b) })
  const coords = editor.view.coordsAtPos(editor.state.selection.from)
  menu.style.left = `${Math.max(8,Math.min(coords.left,innerWidth-248))}px`
  menu.style.top = `${Math.max(8,Math.min(coords.bottom+8,innerHeight-300))}px`; menu.hidden = false
}
function applySlash(item) {
  if (!slashRange) return
  editor.chain().focus().deleteRange(slashRange).run(); item[2](editor)
  $('#slash-menu').hidden = true; slashRange = null
}
function selectionToolbar() {
  if (!editor || currentView !== 'note') return
  const toolbar = $('#note-selection-toolbar'), selection = editor.state.selection
  if (selection.empty) { toolbar.hidden = true; return }
  const coords = editor.view.coordsAtPos(selection.from)
  toolbar.style.left = `${Math.max(8,Math.min(coords.left,innerWidth-180))}px`
  toolbar.style.top = `${Math.max(8,coords.top-43)}px`; toolbar.hidden = false
}
function hideEditorMenus() { for (const id of ['slash-menu','note-selection-toolbar','block-move-menu','block-handle']) $(`#${id}`).hidden = true }
$('#note-selection-toolbar').addEventListener('mousedown',event => event.preventDefault())
$('#note-selection-toolbar').addEventListener('click',event => {
  const format = event.target.closest('[data-format]')?.dataset.format
  if (!editor || !format) return
  if (format === 'link') {
    const href = prompt('链接地址（https:// 或 mailto:）',editor.getAttributes('link').href || 'https://')
    if (href === null) return
    if (!href) editor.chain().focus().unsetLink().run()
    else if (/^(https?:\/\/|mailto:)/i.test(href)) editor.chain().focus().setLink({href}).run()
    else app.toast('请输入有效的 https://、http:// 或 mailto: 链接')
  } else { const names = { bold:'toggleBold',italic:'toggleItalic',strike:'toggleStrike' }; editor.chain().focus()[names[format]]().run() }
})
$('#block-handle').addEventListener('dragstart',event => { draggedBlockIndex = hoveredBlockIndex; event.dataTransfer.setData('application/x-zhi-block',String(hoveredBlockIndex)) })
$('#block-handle').addEventListener('dragend',() => draggedBlockIndex = null)
$('#block-handle').addEventListener('click',event => {
  const menu = $('#block-move-menu'); menu.style.left = `${Math.max(8,event.clientX)}px`; menu.style.top = `${Math.min(event.clientY+15,innerHeight-60)}px`; menu.hidden = !menu.hidden
  let pos = 0; for (let i=0;i<hoveredBlockIndex;i++) pos += editor.state.doc.child(i).nodeSize
  editor.commands.setTextSelection(pos+1)
})
$('#block-move-menu').addEventListener('mousedown',event => event.preventDefault())
$('#block-move-menu').addEventListener('click',event => { const b=event.target.closest('[data-block-move]'); if (b) { moveBlock(editor,Number(b.dataset.blockMove)); hideEditorMenus() } })

function openDialog(title) {
  $('#note-dialog-title').textContent = title; const body = $('#note-dialog-body'); body.replaceChildren()
  if (!$('#note-dialog').open) $('#note-dialog').showModal()
  return body
}
async function historyDialog(offset=0, append=false) {
  if (!page) return
  const id = page.id
  const body = append ? $('#note-dialog-body') : openDialog('版本历史')
  if (!append) stateRow(body,'正在加载历史版本…')
  const result = await api(`/api/pages/${id}/revisions?offset=${offset}`)
  if (!append) body.replaceChildren()
  result.data.forEach(item => {
    const row = el('div','revision-row'), copy = el('div')
    copy.append(el('strong','',`v${item.revision} · ${item.title}`),el('small','',new Date(item.created_at).toLocaleString()))
    row.append(copy,button('查看',() => snapshotDialog(id,item.revision),'text-button'),button('恢复',async () => {
      if (!confirm(`恢复到版本 v${item.revision}？将生成一个新版本。`)) return
      if (!(await saveCurrent())) { app.toast('请先处理未保存内容'); return }
      await post(`/api/pages/${id}/restore`,{ base_revision:page.revision,revision:item.revision })
      $('#note-dialog').close(); await openPage(id); await refreshTree()
    },'text-button')); body.append(row)
  })
  if (result.next_offset !== null) body.append(button('加载更多',async () => { body.lastElementChild.remove(); await historyDialog(result.next_offset,true) },'text-button'))
}
function plainText(body) {
  if (body.type === 'text') return body.text
  if (body.type === 'hardBreak') return '\n'
  const joiner = ['doc','bulletList','orderedList','taskList'].includes(body.type) ? '\n' : ''
  return (body.content || []).map(plainText).join(joiner)
}
async function snapshotDialog(id, revision, source = null) {
  const body = openDialog(`原文版本 v${revision}`)
  stateRow(body,'正在读取版本…')
  try {
    const result = (await api(`/api/pages/${id}/revisions/${revision}`)).data
    body.replaceChildren(el('p','snapshot-notice',source ? '这是回答生成时的原文版本。当前页面可能已经变更或归档。' : '历史版本只读；恢复会创建新版本。'))
    body.append(el('h3','',result.title),el('div','snapshot-content',plainText(result.body_json)))
  } catch (error) {
    stateRow(body,error.message)
    if (source) body.append(el('p','snapshot-notice','仍可查看回答生成时保存的摘录。'),el('div','snapshot-content',source.excerpt || '暂无摘录'))
  }
}
async function moveDialog() {
  const body = openDialog('移动页面'), select = el('select')
  select.setAttribute('aria-label','目标父页面')
  const forbidden = new Set([page.id]); let added = true
  while (added) { added=false; pages.forEach(p => { if (forbidden.has(p.parent_id) && !forbidden.has(p.id)) { forbidden.add(p.id); added=true } }) }
  const root = el('option','','移到根目录'); root.value=''; select.append(root)
  pages.filter(p => !forbidden.has(p.id)).forEach(p => { const o=el('option','',p.title); o.value=p.id; select.append(o) })
  select.value = page.parent_id || ''
  const order = el('select'); order.setAttribute('aria-label','插入位置')
  for (const [value,label] of [['first','放在最前'],['last','放在最后']]) { const o=el('option','',label); o.value=value; order.append(o) }
  body.append(select,order,button('移动',async () => { await stashCurrent(); const parent=select.value || null; await post(`/api/pages/${page.id}/move`,{parent_id:parent,position:order.value === 'first' ? 0 : pages.filter(p => p.parent_id===parent).length}); $('#note-dialog').close(); await refreshTree(); page.parent_id=parent; renderBreadcrumb() }))
}
async function archiveCurrent() {
  if (!confirm('归档此页面及其所有子页面？归档后可恢复，内容会退出搜索和问答。')) return
  await stashCurrent()
  if (dirty()) { app.toast('请先保存或另存草稿，再归档页面');return }
  await post(`/api/pages/${page.id}/archive`)
  clearDraft(page.id); page=null; editSerial=savedSerial=0; clearInterval(pollTimer)
  await refreshTree(); await showArchive()
}
async function showArchive() {
  if (!requireLogin()) return
  await stashCurrent(); setView('archive'); app.closeTools()
  const list=$('#archive-list'); stateRow(list,'正在加载归档页面…')
  const result = (await api('/api/pages/tree?archived=true')).data
  list.replaceChildren()
  const ids=new Set(result.map(p => p.id))
  const roots=result.filter(p => !ids.has(p.parent_id) || result.find(x => x.id===p.parent_id)?.archive_group!==p.archive_group)
  if (!roots.length) stateRow(list,'暂无归档页面。归档的内容会保留在这里。')
  roots.forEach(p => { const row=el('div','archive-row'),copy=el('div','archive-copy'); copy.append(el('strong','',p.title),el('small','',`归档于 ${new Date(p.archived_at).toLocaleString()}`)); row.append(copy,button('恢复页面树',async () => { await post(`/api/pages/${p.id}/unarchive`); await refreshTree(); await showArchive(); app.toast('页面及本次归档的子页面已恢复') })); list.append(row) })
}

function localDraftsDialog() {
  if (!requireLogin()) return
  persistDraft()
  const body=openDialog('恢复本机草稿')
  const entries=Object.keys(localStorage).filter(key=>key.startsWith(`zhi:draft:${userId}:`)).map(key=>{try{return {key,draft:JSON.parse(localStorage.getItem(key))}}catch{return null}}).filter(Boolean)
  if (!entries.length) {stateRow(body,'没有未保存草稿。其他窗口和关闭页面前保留的草稿会显示在这里。');return}
  entries.sort((a,b)=>b.draft.updated_at-a.draft.updated_at).forEach(({key,draft})=>{
    const row=el('div','revision-row'),copy=el('div')
    copy.append(el('strong','',draft.title || '无标题草稿'),el('small','',new Date(draft.updated_at).toLocaleString()))
    row.append(copy,button('另存为新页',async()=>{const id=await newPage(null,{title:`${draft.title || '无标题'}（恢复草稿）`,body_json:draft.body_json});if(id){localStorage.removeItem(key);$('#note-dialog').close()}},'text-button'))
    body.append(row)
  })
}

// Search is navigation, independently of the more expensive RAG request.
let searchSource='all',searchTimer=null,searchSequence=0,searchOffset=null
async function searchWorkspace(offset=0) {
  const sequence=++searchSequence, list=$('#global-search-results')
  if (!offset) stateRow(list,'正在搜索…')
  try {
    const result=await api(`/api/workspace/search?q=${encodeURIComponent($('#global-search-input').value)}&source=${searchSource}&offset=${offset}`)
    if (sequence!==searchSequence) return
    if (!offset) list.replaceChildren()
    if (!result.data.length && !offset) stateRow(list,'没有找到相关内容，试试其他关键词。')
    result.data.forEach(item => { const b=button('',async () => { $('#search-dialog').close(); if (item.source_type==='page') await openPage(item.page_id,item.block_id); else app.previewFile(item.document_id,item.title) },'search-result'); const mark=el('span');mark.innerHTML=icon(item.source_type==='page'?'page':'file');const copy=el('div');copy.append(el('strong','',item.title),el('p','',item.excerpt),el('small','',item.source_type==='page'?'页面':'文件'));b.append(mark,copy);list.append(b) })
    searchOffset=result.next_offset; $('#search-more').hidden=searchOffset===null
  } catch (error) { if (sequence===searchSequence) stateRow(list,error.message,() => searchWorkspace()) }
}
function openSearch() { if (!requireLogin()) return; $('#search-dialog').showModal(); $('#global-search-input').focus(); run(() => searchWorkspace()) }

function refreshScopeOptions() {
  const select=$('#retrieval-scope'),previous=select.value
  select.replaceChildren()
  for (const [value,text] of [['all','全部资料'],['files','仅上传文件']]) { const o=el('option','',text);o.value=value;select.append(o) }
  pages.forEach(p => { for (const kind of ['page','subtree']) { const o=el('option','',`${kind==='page'?'页面':'页面及子页'}：${p.title}`);o.value=`${kind}:${p.id}`;select.append(o) } })
  select.value=[...select.options].some(o=>o.value===previous)?previous:'all'
}
window.workspaceScope=() => { const [type,id]=$('#retrieval-scope').value.split(':');return {type,...(id?{page_id:id}:{})} }

async function openSource(source) {
  if (source.source_type==='memory') {
    try {
      const token=app.token();
      const result=await api(`/api/memory/${source.memory_id}?content_hash=${encodeURIComponent(source.content_hash||'')}`);
      if(token!==app.token())return;
      const body=$('#note-dialog-body');body.replaceChildren();
      $('#note-dialog').dataset.memory='true';
      $('#note-dialog-title').textContent=`记忆 #${source.memory_id} · 完整原文`;
      const text=el('pre','memory-original',result.data.content);body.append(text);
      if(result.data.active===false)body.prepend(el('p','','这是已失效的历史版本，不会作为当前记忆自动召回。'));
      else body.append(button('更新为新版本',()=>{const editor=el('textarea','memory-editor');editor.value=result.data.content;body.replaceChildren(editor,button('保存新版本',async()=>{const saved=await api(`/api/memory/${source.memory_id}/replace`,{method:'POST',body:JSON.stringify({content:editor.value,base_hash:result.data.content_hash})});app.toast(`已保存记忆 #${saved.data.id}，旧版本保留`);$('#note-dialog').close();}));editor.focus();},'text-button'));
      if (!$('#note-dialog').open) $('#note-dialog').showModal();
    } catch(error) {app.toast(error.message||'记忆已删除或无法读取');}
    return;
  }
  if (source.source_type==='web') {
    const url=new URL(source.url);
    if (!['http:','https:'].includes(url.protocol)) throw new Error('无效来源链接');
    window.open(url.href,'_blank','noopener,noreferrer'); return;
  }
  if (source.source_type!=='page') { app.previewFile(source.document_id,source.filename);return }
  try {
    const current=(await api(`/api/pages/${source.page_id}`)).data
    if (current.revision!==source.source_revision) { await snapshotDialog(source.page_id,source.source_revision,source);return }
    app.closeTools(); await openPage(source.page_id,source.block_id)
  } catch { await snapshotDialog(source.page_id,source.source_revision,source) }
}
function showSources(sources) {
  app.openTools(); $('#drawer-title').textContent='引用来源'; $('#reference-panel').hidden=false
  $('.workspace-tabs').hidden=true; $('.workspace-scroll').hidden=true
  const panel=$('#reference-panel');panel.replaceChildren()
  sources.forEach((source,i) => { const card=el('article','reference-card');card.append(el('h3','',`${i+1}. ${source.filename}`),el('p','',source.excerpt));if(source.source_type==='web')card.append(el('small','',`发布时间：${source.published_date||'未核实'} · 检索时间：${source.retrieved_at||'未记录'}`));card.append(button(source.source_type==='memory'?'查看完整记忆':source.source_type==='web'?'打开网页':source.source_type==='page'?'定位原文':'打开文件',() => openSource(source),'text-button'));panel.append(card) })
}
function resetTools() { $('#drawer-title').textContent='工具箱';$('#reference-panel').hidden=true;$('.workspace-tabs').hidden=false;$('.workspace-scroll').hidden=false }

// Relocate existing mode buttons rather than attaching duplicate handlers.
for (const id of ['deep-thinking-button','web-search-button','graph-rag-button','memory-enhanced-button','doc-mode-button']) {
  const b=$(`#${id}`);if (b) $('#composer-tools-menu').append(b)
}
const oldModeList = $('.tool-list-modes')
if (oldModeList && !oldModeList.children.length) { oldModeList.previousElementSibling?.remove(); oldModeList.remove() }
const modeNames={ 'deep-thinking-button':'深度思考','web-search-button':'联网搜索','graph-rag-button':'图谱增强','memory-enhanced-button':'记忆增强','doc-mode-button':'文档模式' }
function renderModes() {
  const chips=$('#composer-mode-chips');chips.replaceChildren()
  for (const [id,name] of Object.entries(modeNames)) if ($(`#${id}`).getAttribute('aria-pressed')==='true') chips.append(button(`${name} ×`,() => $(`#${id}`).click(),'mode-chip'))
}
new MutationObserver(renderModes).observe($('#composer-tools-menu'),{ subtree:true,attributes:true,attributeFilter:['aria-pressed'] })
renderModes()
$('#composer-tools-toggle').addEventListener('click',() => { const menu=$('#composer-tools-menu');menu.hidden=!menu.hidden;$('#composer-tools-toggle').setAttribute('aria-expanded',String(!menu.hidden)) })
$('#new-page').addEventListener('click',() => run(() => newPage()))
$('#library-new-page').addEventListener('click',() => run(() => newPage()))
$('#workspace-search').addEventListener('click',openSearch)
$('#library-nav').addEventListener('click',() => run(async () => { await stashCurrent();setView('library');app.closeTools();await app.loadDocuments() }))
$('#archive-nav').addEventListener('click',() => run(showArchive))
$('#local-drafts').addEventListener('click',localDraftsDialog)
$('#return-chat').addEventListener('click',() => run(showChat))
$('#sidebar-tools').addEventListener('click',() => { resetTools();app.openTools() })
$('#mobile-tools-button').addEventListener('click',resetTools)
$('#note-title').addEventListener('input',markDirty)
$('#note-title').addEventListener('compositionstart',() => {isComposing=true;clearTimeout(saveTimer)})
$('#note-title').addEventListener('compositionend',() => {isComposing=false;markDirty()})
$('#note-favorite').addEventListener('click',() => run(async () => { if (!page)return;const result=(await api(`/api/pages/${page.id}`,{method:'PATCH',body:JSON.stringify({is_favorite:!page.is_favorite})})).data;page.is_favorite=result.is_favorite;renderBreadcrumb();await refreshTree() }))
$('#note-actions').addEventListener('click',event => {
  const action=event.target.closest('[data-note-action]')?.dataset.noteAction
  if (!action || !page)return
  $('#note-actions').open=false
  run(async () => {
    if (action==='child') await newPage(page.id)
    if (action==='move') await moveDialog()
    if (action==='history') await historyDialog()
    if (action==='archive') await archiveCurrent()
    if (action==='reindex') { const result=(await post(`/api/pages/${page.id}/reindex`)).data;renderIndex(result.index);app.toast('已提交索引重试') }
  })
})
$('#ask-note').addEventListener('click',() => run(async () => { if (!(await saveCurrent())) {app.toast('请先保存页面');return}refreshScopeOptions();$('#retrieval-scope').value=`page:${page.id}`;await showChat();app.toast('接下来的问题将仅使用此页面资料') }))
$('#note-retry-save').addEventListener('click',() => run(saveCurrent))
$('#note-view-server').addEventListener('click',() => run(async () => { const remote=(await api(`/api/pages/${page.id}`)).data;const body=openDialog(`服务端版本 v${remote.revision}`);body.append(el('p','snapshot-notice','本地草稿仍然保留。可另存草稿，或明确选择采用服务端内容。'),el('div','snapshot-content',plainText(remote.body_json)),button('采用服务端内容',async () => {if (!confirm('放弃此页本地草稿，采用服务端内容？'))return;clearDraft(page.id);editSerial=savedSerial;conflict=false;$('#note-dialog').close();await openPage(page.id)})) }))
$('#note-copy-draft').addEventListener('click',() => run(async () => { const snapshot={title:`${$('#note-title').value || '无标题'}（草稿副本）`,body_json:editor.getJSON()};await newPage(null,snapshot) }))
$('#global-search-input').addEventListener('input',() => {
  clearTimeout(searchTimer);searchSequence++
  stateRow($('#global-search-results'),'正在搜索…');$('#search-more').hidden=true
  searchTimer=setTimeout(() => run(() => searchWorkspace()),220)
})
document.querySelectorAll('[data-search-source]').forEach(b => b.addEventListener('click',() => {searchSource=b.dataset.searchSource;document.querySelectorAll('[data-search-source]').forEach(x=>x.classList.toggle('is-active',x===b));run(() => searchWorkspace())}))
$('#search-more').addEventListener('click',() => run(() => searchWorkspace(searchOffset)))
$('#search-dialog').addEventListener('close',() => { searchSequence++;clearTimeout(searchTimer);$('#workspace-search').focus() })
for (const dialog of document.querySelectorAll('.workspace-dialog')) dialog.addEventListener('click',event => { if (event.target!==dialog)return;const rect=dialog.getBoundingClientRect();if (event.clientX<rect.left || event.clientX>rect.right || event.clientY<rect.top || event.clientY>rect.bottom) dialog.close() })
document.addEventListener('click',event => {
  if (!event.target.closest('#composer-tools-toggle,#composer-tools-menu')) {$('#composer-tools-menu').hidden=true;$('#composer-tools-toggle').setAttribute('aria-expanded','false')}
  document.querySelectorAll('details.more-menu[open],details.account-menu[open]').forEach(menu => {if (!menu.contains(event.target))menu.open=false})
  if (!event.target.closest('#block-move-menu,#block-handle'))$('#block-move-menu').hidden=true
})
document.addEventListener('keydown',event => {
  if ((event.ctrlKey || event.metaKey) && event.key.toLowerCase()==='k') {event.preventDefault();openSearch()}
  if (event.key==='Escape') { $('#composer-tools-menu').hidden=true;hideEditorMenus();app.closeTools();document.querySelectorAll('details.more-menu[open],details.account-menu[open]').forEach(menu=>menu.open=false) }
})
window.addEventListener('workspace-chat',() => run(showChat))
window.addEventListener('workspace-source',event => run(() => openSource(event.detail.source)))
window.addEventListener('workspace-sources',event => showSources(event.detail.sources))
window.addEventListener('workspace-logout',() => {
  clearTimeout(saveTimer);clearInterval(pollTimer);navigation++
  if (userId) Object.keys(localStorage).filter(key=>key.startsWith(`zhi:draft:${userId}:`)).forEach(key=>localStorage.removeItem(key))
  page=null;editSerial=savedSerial=0;conflict=false
})
window.addEventListener('workspace-user',event => {
  const next=event.detail.userid
  if (next===userId) return
  persistDraft();navigation++;userId=next;page=null;pages=[];editSerial=savedSerial=0;conflict=false
  clearTimeout(saveTimer);clearInterval(pollTimer)
  if (editor) {editor.destroy();editor=null}
  if (!next) {setView('chat');for(const dialog of document.querySelectorAll('dialog[open]'))dialog.close()}
  run(refreshTree)
})
window.addEventListener('storage',event => {
  if (event.key!=='access_token')return
  if (!event.newValue) {
    clearTimeout(saveTimer);clearInterval(pollTimer);navigation++
    page=null;editSerial=savedSerial=0;conflict=false
  }
  run(()=>app.refreshLogin())
})
window.addEventListener('beforeunload',event => {if (dirty()) {persistDraft();event.preventDefault();event.returnValue=''}})
window.addEventListener('pagehide',persistDraft)
window.addEventListener('online',() => {if (dirty()&&!conflict)run(saveCurrent);run(refreshTree)})
document.addEventListener('visibilitychange',() => {if (document.hidden)persistDraft()})
$('#pdf-to-word-button').addEventListener('click',() => run(async () => {await stashCurrent();setView('library');app.closeTools()}))
setView('chat');run(refreshTree)

window.addEventListener("workspace-user",()=>{const dialog=document.querySelector("#note-dialog");if(dialog.dataset.memory==="true"){dialog.close();document.querySelector("#note-dialog-body").replaceChildren();delete dialog.dataset.memory;}});
