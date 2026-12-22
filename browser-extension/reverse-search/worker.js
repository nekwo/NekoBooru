// Service worker: reverse image search - the per-service menu items, frame
// capture, and handing the media to Google Lens, TinEye or trace.moe. The
// folder's door in the worker, NekoBooruReverseSearch, is at the end of this
// file; reverse-upload-store.js and the trace-moe files load first.

const REVERSE_MENU_ID = 'nekobooru-reverse'
const REVERSE_PAGE_MENU_ID = 'nekobooru-reverse-page'
const REVERSE_OPEN_ALL_ID = 'nekobooru-reverse-all'
const REVERSE_PAGE_OPEN_ALL_ID = 'nekobooru-reverse-page-all'
const REVERSE_FRAME_ID = 'nekobooru-reverse-frame'
const REVERSE_PAGE_FRAME_ID = 'nekobooru-reverse-page-frame'
const REVERSE_SEARCH_SERVICES = [
  {
    id: 'saucenao',
    title: 'SauceNAO',
    upload: 'saucenao',
  },
  {
    id: 'iqdb',
    title: 'IQDB',
    upload: 'iqdb',
  },
  {
    id: 'tineye',
    title: 'TinEye',
    upload: 'tineye',
  },
  {
    id: 'google',
    title: 'Google Lens',
    upload: 'google',
  },
  {
    id: 'trace',
    title: 'trace.moe',
    upload: 'trace',
  },
]

const NEKOBOORU_PAGE_PATTERNS = [
  'http://localhost/*',
  'https://localhost/*',
  'http://127.0.0.1/*',
  'https://127.0.0.1/*',
]

function addReverseSearchMenuItems(instanceUrl) {
  const reversePagePatterns = [
    ...NekoBooruCapture.OVERLAY_PLAYER_PAGES,
    ...NEKOBOORU_PAGE_PATTERNS,
    ...documentPatternsForInstanceUrl(instanceUrl),
  ]
  chrome.contextMenus.create({
    id: REVERSE_MENU_ID,
    title: 'NekoBooru reverse image search',
    contexts: ['image', 'video'],
  })
  chrome.contextMenus.create({
    id: REVERSE_OPEN_ALL_ID,
    parentId: REVERSE_MENU_ID,
    title: 'Open all',
    contexts: ['image', 'video'],
  })
  for (const service of REVERSE_SEARCH_SERVICES) {
    chrome.contextMenus.create({
      id: reverseMenuItemId(service.id),
      parentId: REVERSE_MENU_ID,
      title: service.title,
      contexts: ['image', 'video'],
    })
  }
  chrome.contextMenus.create({
    id: REVERSE_FRAME_ID,
    parentId: REVERSE_MENU_ID,
    title: 'Download current frame PNG',
    contexts: ['image', 'video'],
  })
  chrome.contextMenus.create({
    id: REVERSE_PAGE_MENU_ID,
    title: 'NekoBooru reverse image search',
    contexts: ['page'],
    documentUrlPatterns: reversePagePatterns,
  })
  chrome.contextMenus.create({
    id: REVERSE_PAGE_OPEN_ALL_ID,
    parentId: REVERSE_PAGE_MENU_ID,
    title: 'Open all from page URL',
    contexts: ['page'],
    documentUrlPatterns: reversePagePatterns,
  })
  for (const service of REVERSE_SEARCH_SERVICES) {
    chrome.contextMenus.create({
      id: reversePageMenuItemId(service.id),
      parentId: REVERSE_PAGE_MENU_ID,
      title: service.title,
      contexts: ['page'],
      documentUrlPatterns: reversePagePatterns,
    })
  }
  chrome.contextMenus.create({
    id: REVERSE_PAGE_FRAME_ID,
    parentId: REVERSE_PAGE_MENU_ID,
    title: 'Download current frame PNG',
    contexts: ['page'],
    documentUrlPatterns: reversePagePatterns,
  })
}

function documentPatternsForInstanceUrl(raw) {
  if (!raw) return []
  try {
    const url = new URL(raw)
    const protocol = url.protocol === 'https:' ? 'https' : 'http'
    if (!url.hostname) return []
    return [`${protocol}://${url.hostname}/*`]
  } catch {
    return []
  }
}

async function isTrustedNekoBooruPage(raw) {
  try {
    const page = new URL(raw)
    if (['localhost', '127.0.0.1'].includes(page.hostname)) return true
    const stored = await chrome.storage.sync.get('instanceUrl')
    if (!stored?.instanceUrl) return false
    return page.origin === new URL(stored.instanceUrl).origin
  } catch {
    return false
  }
}

// The reverse-search button on a post page of the web app. Only the user's own
// instance may ask, and only for its own media.
async function reverseSearchFromPage(msg, tab) {
  if (!await isTrustedNekoBooruPage(tab?.url || '')) {
    throw new Error('Reverse search requests are only accepted from your NekoBooru instance.')
  }
  const pageUrl = new URL(tab.url)
  const src = new URL(msg.src || '', pageUrl)
  if (src.origin !== pageUrl.origin) {
    throw new Error('The post media must come from the same NekoBooru instance.')
  }
  // The page sends the image itself when it can: media URLs need the
  // instance's login, and this worker's fetch does not carry its cookie.
  const dataUrl = typeof msg.dataUrl === 'string' && msg.dataUrl.startsWith('data:image/') ? msg.dataUrl : ''
  const info = {
    srcUrl: src.href,
    pageUrl: pageUrl.href,
    mediaType: dataUrl ? 'image' : msg.mediaType || 'image',
    frameId: 0,
    dataUrl,
    filename: msg.filename || '',
  }
  const services = msg.mode === 'all'
    ? REVERSE_SEARCH_SERVICES
    : REVERSE_SEARCH_SERVICES.filter((item) => item.id === msg.mode)
  if (!services.length) throw new Error('Unknown reverse-search mode.')
  services.forEach((service, index) => {
    openReverseUpload(service, tab, info, index === 0)
  })
  return { ok: true, count: services.length }
}

function reverseMenuItemId(serviceId) {
  return `${REVERSE_MENU_ID}-${serviceId}`
}

function reversePageMenuItemId(serviceId) {
  return `${REVERSE_PAGE_MENU_ID}-${serviceId}`
}

function handleReverseSearchClick(info, tab) {
  const id = String(info.menuItemId || '')
  const isFrame = id === REVERSE_FRAME_ID || id === REVERSE_PAGE_FRAME_ID
  const isOpenAll = id === REVERSE_OPEN_ALL_ID || id === REVERSE_PAGE_OPEN_ALL_ID
  const service = REVERSE_SEARCH_SERVICES.find((item) => (
    id === reverseMenuItemId(item.id) || id === reversePageMenuItemId(item.id)
  ))
  if (!isFrame && !isOpenAll && !service) return

  if (isFrame) {
    captureCurrentFrame(tab, info)
    return
  }

  if (!(info.srcUrl || NekoBooruCapture.lastClick().mediaUrl || info.pageUrl || tab?.url)) {
    notifyReverseSearch('No media URL found for this right-click.')
    return
  }
  if (isOpenAll) {
    for (const item of REVERSE_SEARCH_SERVICES) openReverseUpload(item, tab, info, false)
    return
  }
  openReverseUpload(service, tab, info, true)
}

function openReverseSearchTab(url, tab, active) {
  const opts = { url, active }
  if (tab?.windowId != null) opts.windowId = tab.windowId
  chrome.tabs.create(opts, () => {
    const error = chrome.runtime.lastError
    if (error) notifyReverseSearch(error.message || 'Could not open reverse search tab.')
  })
}

async function captureCurrentFrame(tab, info) {
  try {
    if (!tab?.id) throw new Error('No active tab.')
    const frameId = Number.isInteger(info.frameId) ? info.frameId : 0
    const result = await NekoBooruCapture.askPage(tab.id, frameId, { type: 'nekobooru-capture-current-frame' })
    const fallbackUrl = info.srcUrl || NekoBooruCapture.lastClick().mediaUrl
    if (!result.ok && fallbackUrl) {
      await chrome.downloads.download({
        url: NekoBooruMediaUrls.normalizeUploadSrcUrl(fallbackUrl),
        filename: frameFallbackFilename(fallbackUrl),
        saveAs: false,
      })
      return
    }
    if (!result.ok) throw new Error(result.error || 'Could not capture frame.')
    await chrome.downloads.download({
      url: result.dataUrl,
      filename: result.filename || 'nekobooru-frame.png',
      saveAs: false,
    })
  } catch (e) {
    notifyReverseSearch(e.message || 'Could not capture the current media frame.')
  }
}

async function openReverseUpload(service, tab, info, active = true) {
  if (service.upload === 'trace') {
    openTraceMoeUpload(tab, info, active)
    return
  }
  if (service.upload === 'tineye') {
    openTinEyeUpload(tab, info, active)
    return
  }
  if (service.upload === 'google') {
    openGoogleLensUpload(tab, info, active)
    return
  }

  try {
    const blob = await blobForReverseSearch(tab, info)
    const key = `${service.id}-${Date.now()}-${Math.random().toString(36).slice(2)}`
    await saveReverseUpload(key, {
      blob,
      filename: reverseUploadFilename(info),
      savedAt: Date.now(),
    })
    const params = new URLSearchParams({ key, service: service.upload })
    const url = `${chrome.runtime.getURL('reverse-search/reverse-form-upload.html')}?${params.toString()}`
    openReverseSearchTab(url, tab, active)
  } catch (e) {
    notifyReverseSearch(e.message || `${service.title} upload failed.`)
  }
}

async function openTraceMoeUpload(tab, info, active = true) {
  let blob
  try {
    blob = await blobForReverseSearch(tab, info, { landscape: true })
  } catch (e) {
    // A frame of cross-origin media (Gelbooru's video and GIF CDN) cannot be
    // read back from the page. trace.moe can fetch a public URL itself, video
    // included, so hand it the address instead.
    const publicUrl = await publicMediaUrl(info.srcUrl || NekoBooruCapture.lastClick().mediaUrl)
    if (publicUrl) {
      openReverseSearchTab(`https://trace.moe/?url=${encodeURIComponent(publicUrl)}`, tab, active)
      return
    }
    notifyReverseSearch(e.message || 'trace.moe upload failed.')
    return
  }
  try {
    const dataUrl = await NekoBooruMediaFiles.blobToDataUrl(blob)
    const created = await createReverseSearchTab('https://trace.moe/', tab, active)
    await waitForTabComplete(created.id)
    const [result] = await chrome.scripting.executeScript({
      target: { tabId: created.id },
      func: injectTraceMoeUpload,
      args: [dataUrl, reverseUploadFilename(info)],
    })
    if (!result?.result?.ok) throw new Error(result?.result?.error || 'trace.moe upload injection failed.')
  } catch (e) {
    notifyReverseSearch(e.message || 'trace.moe upload failed.')
  }
}

async function openTinEyeUpload(tab, info, active = true) {
  try {
    const blob = await blobForReverseSearch(tab, info)
    const dataUrl = await NekoBooruMediaFiles.blobToDataUrl(blob)
    const created = await createReverseSearchTab('https://tineye.com/', tab, active)
    await waitForTabComplete(created.id, 'TinEye')
    const [result] = await chrome.scripting.executeScript({
      target: { tabId: created.id },
      func: injectTinEyeUpload,
      args: [dataUrl, reverseUploadFilename(info)],
    })
    if (!result?.result?.ok) throw new Error(result?.result?.error || 'TinEye upload injection failed.')
  } catch (e) {
    notifyReverseSearch(e.message || 'TinEye upload failed.')
  }
}

function createReverseSearchTab(url, tab, active) {
  return new Promise((resolve, reject) => {
    const opts = { url, active }
    if (tab?.windowId != null) opts.windowId = tab.windowId
    chrome.tabs.create(opts, (created) => {
      const error = chrome.runtime.lastError
      if (error) reject(new Error(error.message || 'Could not open reverse search tab.'))
      else resolve(created)
    })
  })
}

function waitForTabComplete(tabId, serviceName = 'reverse-search site') {
  return new Promise((resolve, reject) => {
    const timeout = setTimeout(() => {
      chrome.tabs.onUpdated.removeListener(listener)
      reject(new Error(`${serviceName} did not finish loading.`))
    }, 30000)
    const listener = (updatedTabId, changeInfo) => {
      if (updatedTabId !== tabId || changeInfo.status !== 'complete') return
      clearTimeout(timeout)
      chrome.tabs.onUpdated.removeListener(listener)
      resolve()
    }
    chrome.tabs.onUpdated.addListener(listener)
    chrome.tabs.get(tabId, (loadedTab) => {
      if (chrome.runtime.lastError) return
      if (loadedTab?.status === 'complete') {
        clearTimeout(timeout)
        chrome.tabs.onUpdated.removeListener(listener)
        resolve()
      }
    })
  })
}

// Google answers a plain form post to lens.google.com/v3/upload with 403 now,
// so this opens Google's home page and hands the file to Lens's own upload box.
async function openGoogleLensUpload(tab, info, active = true) {
  try {
    const blob = await blobForReverseSearch(tab, info)
    const dataUrl = await NekoBooruMediaFiles.blobToDataUrl(blob)
    const created = await createReverseSearchTab('https://www.google.com/webhp', tab, active)
    await waitForTabComplete(created.id, 'Google')
    const [result] = await chrome.scripting.executeScript({
      target: { tabId: created.id },
      func: injectGoogleLensUpload,
      args: [dataUrl, reverseUploadFilename(info)],
    })
    if (!result?.result?.ok) throw new Error(result?.result?.error || 'Google Lens upload injection failed.')
  } catch (e) {
    notifyReverseSearch(e.message || 'Google Lens upload failed.')
  }
}

async function injectGoogleLensUpload(dataUrl, filename) {
  const wait = (ms) => new Promise((resolve) => setTimeout(resolve, ms))
  const inputSelector = 'input[type="file"][name="encoded_image"]'
  const buttonSelector = 'div[data-base-lens-url], div[data-is-images-mode], [aria-label="Search by image"]'
  let input = document.querySelector(inputSelector)
  let clicked = false
  for (let i = 0; !input && i < 150; i += 1) {
    // The upload box only exists once the camera button has been opened.
    const button = document.querySelector(buttonSelector)
    if (button && !clicked) {
      button.click()
      clicked = true
    }
    await wait(100)
    input = document.querySelector(inputSelector)
  }
  if (!input) {
    return {
      ok: false,
      error: location.pathname.startsWith('/sorry')
        ? 'Google is asking for a CAPTCHA. Open google.com once, finish it, then try again.'
        : 'Could not find the Google Lens upload box. Accept or dismiss any Google consent prompt, then try again.',
    }
  }

  const response = await fetch(dataUrl)
  const blob = await response.blob()
  const transfer = new DataTransfer()
  transfer.items.add(new File([blob], filename || 'nekobooru-search.png', { type: blob.type || 'image/png' }))
  input.files = transfer.files
  input.dispatchEvent(new Event('change', { bubbles: true }))
  return { ok: true }
}

async function injectTinEyeUpload(dataUrl, filename) {
  const wait = (ms) => new Promise((resolve) => setTimeout(resolve, ms))
  const fileInputSelector = 'input[type="file"]'
  let input = document.querySelector(fileInputSelector)
  for (let i = 0; !input && i < 300; i += 1) {
    await wait(100)
    input = document.querySelector(fileInputSelector)
  }
  if (!input) {
    return {
      ok: false,
      error: document.title.includes('Just a moment')
        ? 'TinEye is still on its browser check. Open TinEye once, let it finish, then try again.'
        : 'Could not find the TinEye upload input.',
    }
  }

  const response = await fetch(dataUrl)
  const blob = await response.blob()
  const file = new File([blob], filename || 'nekobooru-search.png', {
    type: blob.type || 'image/png',
  })
  const transfer = new DataTransfer()
  transfer.items.add(file)
  input.files = transfer.files
  input.dispatchEvent(new Event('input', { bubbles: true }))
  input.dispatchEvent(new Event('change', { bubbles: true }))

  await wait(500)
  const submit = input.form?.querySelector('button[type="submit"], input[type="submit"], button:not([type])')
  if (submit && !submit.disabled) submit.click()
  else if (input.form?.requestSubmit) input.form.requestSubmit()

  return { ok: true }
}

async function injectTraceMoeUpload(dataUrl, filename) {
  const wait = (ms) => new Promise((resolve) => setTimeout(resolve, ms))
  let image = document.querySelector('#originalImage')
  for (let i = 0; !image && i < 150; i += 1) {
    await wait(100)
    image = document.querySelector('#originalImage')
  }
  if (!image) return { ok: false, error: 'Could not find the trace.moe search image target.' }

  image.src = dataUrl
  return { ok: true }
}

function reverseUploadFilename(info) {
  if (info.dataUrl && info.filename) return info.filename
  const raw = info.srcUrl || NekoBooruCapture.lastClick().mediaUrl || ''
  const base = NekoBooruMediaFiles.filenameFromUrl(raw || 'nekobooru-search.png')
  if (shouldCaptureFrameForUpload(info, raw)) return base.replace(/\.[^.]+$/, '') + '-frame.png'
  if (/\.(png|jpe?g|gif|webp|bmp)$/i.test(base)) return base
  return base.replace(/\.[^.]+$/, '') + '.png'
}

// A media URL another site's server can fetch: http(s), and not this
// NekoBooru instance (its media needs the login) or another local address.
async function publicMediaUrl(raw) {
  let url
  try {
    url = new URL(NekoBooruMediaUrls.normalizeUploadSrcUrl(raw || ''))
  } catch {
    return ''
  }
  if (!/^https?:$/.test(url.protocol)) return ''
  if (['localhost', '127.0.0.1', '[::1]'].includes(url.hostname)) return ''
  if (await isTrustedNekoBooruPage(url.href)) return ''
  return url.href
}

async function blobForReverseSearch(tab, info, options = {}) {
  if (info.dataUrl) return dataUrlToBlob(info.dataUrl)
  const directUrl = info.srcUrl || NekoBooruCapture.lastClick().mediaUrl
  const preferFrame = shouldCaptureFrameForUpload(info, directUrl)
  if (directUrl && !preferFrame) {
    try {
      const response = await fetch(NekoBooruMediaUrls.normalizeUploadSrcUrl(directUrl), { credentials: 'include' })
      if (response.ok) return await response.blob()
    } catch {
      // Fall back to content-script frame capture below.
    }
  }

  if (!tab?.id) throw new Error('No active tab for frame capture.')
  const frameId = Number.isInteger(info.frameId) ? info.frameId : 0
  const result = await NekoBooruCapture.askPage(tab.id, frameId, {
    type: 'nekobooru-capture-current-frame',
    landscape: !!options.landscape,
  })
  if (!result.ok || !result.dataUrl) {
    // A GIF is still an image every provider takes: when its frame cannot be
    // read back (cross-origin), send the file itself.
    if (directUrl && /\.gif(?:$|[?#])/i.test(directUrl)) {
      try {
        const response = await fetch(NekoBooruMediaUrls.normalizeUploadSrcUrl(directUrl), { credentials: 'include' })
        if (response.ok) return await response.blob()
      } catch {
        // Fall through to the capture error.
      }
    }
    throw new Error(result.error || 'Could not capture media frame.')
  }
  return dataUrlToBlob(result.dataUrl)
}

function shouldCaptureFrameForUpload(info, raw = '') {
  const target = String(raw || info?.srcUrl || NekoBooruCapture.lastClick().mediaUrl || '').toLowerCase()
  const mediaType = String(info?.mediaType || NekoBooruCapture.lastClick().mediaType || '').toLowerCase()
  return (
    mediaType === 'video' ||
    target.includes('.mp4') ||
    target.includes('.webm') ||
    target.includes('.mov') ||
    target.includes('.m4v') ||
    target.includes('.gif')
  )
}

function dataUrlToBlob(dataUrl) {
  const match = String(dataUrl || '').match(/^data:([^;,]+)?(;base64)?,([\s\S]*)$/)
  if (!match) throw new Error('Captured frame was not a valid image.')
  const mime = match[1] || 'image/png'
  const isBase64 = !!match[2]
  const raw = isBase64 ? atob(match[3]) : decodeURIComponent(match[3])
  const bytes = new Uint8Array(raw.length)
  for (let i = 0; i < raw.length; i += 1) bytes[i] = raw.charCodeAt(i)
  return new Blob([bytes], { type: mime })
}

function notifyReverseSearch(message) {
  NekoBooruNotify.notify('NekoBooru reverse image search', message)
}

function frameFallbackFilename(raw) {
  const name = NekoBooruMediaFiles.filenameFromUrl(raw)
  if (/\.[a-z0-9]{2,5}$/i.test(name)) return name.replace(/(\.[a-z0-9]{2,5})$/i, '-frame$1')
  return `${name}-frame`
}

globalThis.NekoBooruReverseSearch = {
  addMenuItems: addReverseSearchMenuItems,
  openFromClick: handleReverseSearchClick,
  openFromPage: reverseSearchFromPage,
  lookupTraceMoeSeries,
}
