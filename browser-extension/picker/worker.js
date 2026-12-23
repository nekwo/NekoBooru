// Service worker: "Insert media from NekoBooru" - its menu item, opening the
// picker, and handing the chosen media to the page. The folder's door in the
// worker, NekoBooruPicker, is at the end of this file.

const INSERT_MENU_ID = 'nekobooru-insert'

// Only show while composing in an editable field. The picker copies media
// to the clipboard for the user to paste into that same text area/editor.
function addPickerMenuItems() {
  chrome.contextMenus.create({
    id: INSERT_MENU_ID,
    title: 'Insert media from NekoBooru…',
    contexts: ['editable'],
  })
}

async function openPickerFromClick(info, tab) {
  if (info.menuItemId !== INSERT_MENU_ID) return
  const params = new URLSearchParams()
  if (tab?.id != null) params.set('targetTabId', String(tab.id))
  if (info.frameId != null) params.set('targetFrameId', String(info.frameId))
  await NekoBooruCapture.openPopup('picker/picker.html', params, tab)
}

async function pasteMediaIntoTab(msg) {
  const tabId = Number(msg.tabId)
  if (!tabId || !msg.url) throw new Error('Missing target tab or media URL.')
  // The URL is the instance's own media route, which requires the
  // logged-in user like the rest of the API - a plain fetch() here 401s.
  const response = await NekoAuth.authFetch(await ownMediaUrl(msg.url))
  if (!response.ok) throw new Error(`Could not fetch media (HTTP ${response.status}).`)
  const blob = await response.blob()
  const type = response.headers.get('content-type') || ''
  const filename = msg.filename || NekoBooruMediaFiles.filenameFromUrl(msg.url, type)
  return NekoBooruCapture.askPage(tabId, Number.isInteger(msg.frameId) ? msg.frameId : 0, {
    type: 'nekobooru-paste-media-file',
    filename,
    mime: msg.mime || blob.type || type || mediaMimeFromFilename(filename),
    dataUrl: await NekoBooruMediaFiles.blobToDataUrl(blob),
    size: blob.size,
  })
}

// The account's token goes nowhere but to the media of the saved instance.
async function ownMediaUrl(address) {
  const { instanceUrl } = await chrome.storage.sync.get('instanceUrl')
  try {
    const url = new URL(address).href
    if (url.startsWith(new URL(`${instanceUrl.replace(/\/+$/, '')}/api/media/`).href)) return url
  } catch { /* one of the two is no address */ }
  throw new Error('This is not a file of your NekoBooru.')
}

function mediaMimeFromFilename(filename = '') {
  const lower = filename.toLowerCase()
  if (lower.endsWith('.mp4')) return 'video/mp4'
  if (lower.endsWith('.webm')) return 'video/webm'
  if (lower.endsWith('.gif')) return 'image/gif'
  if (lower.endsWith('.png')) return 'image/png'
  if (lower.endsWith('.jpg') || lower.endsWith('.jpeg')) return 'image/jpeg'
  return 'application/octet-stream'
}

globalThis.NekoBooruPicker = {
  addMenuItems: addPickerMenuItems,
  openFromClick: openPickerFromClick,
  pasteIntoTab: pasteMediaIntoTab,
}
