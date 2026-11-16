/* Native workbench behaviour inspired by Astryx's dialog/navigation patterns.
 * Does not issue API requests, create tasks, or change document/chat persistence. */
const $ = selector => document.querySelector(selector)
const sidebar = $('.sidebar'), main = $('.chat-shell'), appRoot = $('.app')
const drawer = $('#workspace-panel'), auth = $('#auth-modal')
const desktopToggle = $('#sidebar-toggle'), mobileToggle = $('#mobile-sidebar-button')
const narrow = window.matchMedia('(max-width:700px)')
drawer.setAttribute('role', 'dialog')
drawer.setAttribute('aria-modal', 'true')
const preferenceKey = 'zhi:ui:sidebar-collapsed'
let collapsed = false
try { collapsed = localStorage.getItem(preferenceKey) === 'true' } catch { /* Storage can be disabled. */ }
let lastTrigger = null, drawerTrigger = null, hadDrawer = false, hadSidebar = false, hadAuth = false

document.addEventListener('pointerdown', event => {
  const target = event.target.closest('button,summary,a,input')
  if (target && !drawer.contains(target) && !auth.contains(target)) lastTrigger = target
}, true)
document.addEventListener('focusin', event => {
  if (!drawer.contains(event.target) && !auth.contains(event.target)) lastTrigger = event.target
})

function focusable(root) {
  return [...root.querySelectorAll('button,input,select,textarea,a[href],summary,[tabindex]:not([tabindex="-1"])')]
    .filter(el => !el.disabled && !el.closest('[inert]') && el.getClientRects().length && getComputedStyle(el).visibility !== 'hidden')
}
function syncPanels() {
  const isAuth = !auth.hidden
  const isDrawer = document.body.classList.contains('tools-open')
  const isSidebar = narrow.matches && document.body.classList.contains('sidebar-open')
  appRoot.inert = isAuth
  main.inert = isDrawer || isSidebar
  sidebar.inert = isDrawer || (narrow.matches ? !isSidebar : collapsed)
  drawer.toggleAttribute('inert', !isDrawer)
  mobileToggle.setAttribute('aria-expanded', String(isSidebar))
  mobileToggle.setAttribute('aria-label', isSidebar ? '关闭导航' : '打开导航')
  desktopToggle.setAttribute('aria-expanded', String(!collapsed))
  desktopToggle.setAttribute('aria-label', collapsed ? '展开侧栏' : '收起侧栏')
  desktopToggle.title = collapsed ? '展开侧栏' : '收起侧栏'
  if (isDrawer && !hadDrawer) drawerTrigger = lastTrigger
  if (!isDrawer && hadDrawer && !isAuth && (drawer.contains(document.activeElement) || document.activeElement === document.body)) {
    const trigger = drawerTrigger?.isConnected && !drawerTrigger.closest('[inert]') && drawerTrigger.getClientRects().length
      ? drawerTrigger : $('#mobile-tools-button')
    trigger.focus()
  }
  if (isSidebar && !hadSidebar && !isAuth) focusable(sidebar)[0]?.focus()
  if (!isSidebar && hadSidebar && !isAuth && (sidebar.contains(document.activeElement) || document.activeElement === document.body)) mobileToggle.focus()
  if (!isAuth && hadAuth) {
    const fallback = narrow.matches ? mobileToggle : $('.account-menu summary')
    const trigger = lastTrigger?.isConnected && !lastTrigger.closest('[inert]') && lastTrigger.getClientRects().length ? lastTrigger : fallback
    trigger?.focus()
  }
  hadDrawer = isDrawer; hadSidebar = isSidebar; hadAuth = isAuth
}
function applySidebar() {
  document.body.classList.toggle('sidebar-collapsed', collapsed)
  $('#message-input').placeholder = narrow.matches ? '问一个问题，或聊聊你的资料…' : '问一个问题，或从你的资料里找答案…'
  syncPanels()
}
desktopToggle.addEventListener('click', () => {
  collapsed = !collapsed
  try { localStorage.setItem(preferenceKey, String(collapsed)) } catch { /* Preference is optional. */ }
  applySidebar()
})
let searchFromTopbar = false
$('#topbar-search').addEventListener('click', () => { searchFromTopbar = true; $('#workspace-search').click() })
$('#search-dialog').addEventListener('close', () => {
  if (searchFromTopbar || sidebar.inert) $('#topbar-search').focus()
  searchFromTopbar = false
})
function closeAuth() {
  auth.hidden = true
  $('#login-password').value = ''
  syncPanels()
}
$('#auth-close').addEventListener('click', closeAuth)
auth.addEventListener('click', event => { if (event.target === auth) closeAuth() })

document.addEventListener('keydown', event => {
  // Search inputs can consume Escape to clear text before the native dialog sees
  // it. Close the modal explicitly; never interrupt an IME composition session.
  if (event.isComposing) return
  const modal = [...document.querySelectorAll('dialog[open]')].at(-1)
  if (modal) {
    if (event.key === 'Escape') { event.preventDefault(); event.stopImmediatePropagation(); modal.close() }
    return
  }
  let root = !auth.hidden ? auth : document.body.classList.contains('tools-open') ? drawer
    : narrow.matches && document.body.classList.contains('sidebar-open') ? sidebar : null
  if (!root) return
  if (event.key === 'Escape') {
    event.preventDefault(); event.stopImmediatePropagation()
    if (root === auth) closeAuth()
    else if (root === drawer) { window.ZhiApp.closeTools(); syncPanels() }
    else { document.body.classList.remove('sidebar-open'); syncPanels() }
    return
  }
  if (event.key === 'Tab') {
    const items = focusable(root), first = items[0], last = items.at(-1)
    if (!first) { event.preventDefault(); return }
    if (!root.contains(document.activeElement)) { event.preventDefault(); first.focus(); return }
    if (event.shiftKey && document.activeElement === first) { event.preventDefault(); last.focus() }
    else if (!event.shiftKey && document.activeElement === last) { event.preventDefault(); first.focus() }
  }
}, true)

new MutationObserver(syncPanels).observe(document.body, {attributes:true, attributeFilter:['class']})
new MutationObserver(syncPanels).observe(auth, {attributes:true, attributeFilter:['hidden']})
narrow.addEventListener('change', () => {
  document.body.classList.remove('sidebar-open')
  applySidebar()
})
function markCurrent() {
  document.querySelectorAll('.primary-nav .nav-button,.sidebar-bottom-nav .nav-button').forEach(button => {
    if (button.classList.contains('is-active')) button.setAttribute('aria-current', 'page')
    else button.removeAttribute('aria-current')
  })
}
new MutationObserver(markCurrent).observe($('.primary-nav'), {subtree:true, attributes:true, attributeFilter:['class']})
applySidebar()
markCurrent()
