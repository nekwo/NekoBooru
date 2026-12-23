// Service worker: what the reader last right-clicked, asking the page about it,
// and popups placed next to it. The folder's door in the worker,
// NekoBooruCapture, is put together at the end of this file; x-media-cache.js
// loads first.

const POPUP_WIDTH = 500
const POPUP_HEIGHT = 680

// Single-page-app players (X, etc.) that hijack the right-click and overlay the
// <video>, so the click often lands on a non-media element. Only here do the
// menus offer a page-context entry; ordinary video sites (Reddit, YouTube…)
// keep just the media-context item.
const OVERLAY_PLAYER_PAGES = [
  '*://x.com/*', '*://*.x.com/*',
  '*://twitter.com/*', '*://*.twitter.com/*',
  '*://*.instagram.com/*',
  '*://*.tiktok.com/*',
  '*://*.redgifs.com/*',
]

// The last right-click as track-cursor.js reported it. The cursor (screen
// coords) opens the popup near the pointer; hasVideo lets the download route a
// poster/overlay click to yt-dlp; instagramUsername is the post's author, read
// from the page.
let lastClick = { cursor: null, hasVideo: false, postUrl: '', mediaUrl: '', mediaType: '', instagramUsername: '' }

function rememberClick(msg, sender) {
  const text = (value) => (typeof value === 'string' ? value : '')
  lastClick = {
    cursor: { x: msg.x, y: msg.y },
    hasVideo: !!msg.hasVideo,
    postUrl: text(msg.postUrl) || sender.tab?.url || '',
    mediaUrl: text(msg.mediaUrl),
    mediaType: text(msg.mediaType),
    instagramUsername: text(msg.instagramUsername),
  }
  const captured = capturedXMediaFromPage(lastClick.postUrl, lastClick.mediaUrl, lastClick.mediaType)
  if (captured) cacheXMedia([captured])
}

// Ask the content script in a frame, injecting it first where the tab was open
// before the extension was (re)loaded.
async function askPage(tabId, frameId, payload) {
  const first = await sendMessageToFrame(tabId, frameId, payload)
  if (first.ok || !isMissingContentScriptError(first.error)) return first

  const injected = await injectContentScript(tabId, frameId)
  if (!injected.ok) return injected

  const retry = await sendMessageToFrame(tabId, frameId, payload)
  if (retry.ok) return retry
  return {
    ok: false,
    error: retry.error || 'Paste helper injected, but the page did not answer.',
  }
}

function sendMessageToFrame(tabId, frameId, payload) {
  return new Promise((resolve) => {
    chrome.tabs.sendMessage(tabId, payload, { frameId }, (result) => {
      const error = chrome.runtime.lastError
      if (error) {
        resolve({ ok: false, error: error.message || 'Could not reach page paste helper.' })
        return
      }
      resolve(result || { ok: false, error: 'No paste response from page.' })
    })
  })
}

function injectContentScript(tabId, frameId) {
  return new Promise((resolve) => {
    if (!chrome.scripting?.executeScript) {
      resolve({ ok: false, error: 'Paste helper is not available until the target tab is reloaded.' })
      return
    }
    chrome.scripting.executeScript(
      {
        target: { tabId, frameIds: [frameId] },
        files: ['shared/instagram-user.js', 'shared/media-urls.js', 'capture/track-cursor-paste.js', 'capture/track-cursor-x.js', 'capture/track-cursor.js'],
      },
      () => {
        const error = chrome.runtime.lastError
        if (error) {
          resolve({ ok: false, error: error.message || 'Could not inject paste helper into the target tab.' })
          return
        }
        resolve({ ok: true })
      },
    )
  })
}

function isMissingContentScriptError(message = '') {
  const lower = String(message).toLowerCase()
  return lower.includes('receiving end does not exist') || lower.includes('could not establish connection')
}

async function openPopup(page, params, tab, height = POPUP_HEIGHT) {
  const opts = {
    url: chrome.runtime.getURL(page) + '?' + params.toString(),
    type: 'popup',
    width: POPUP_WIDTH,
    height,
  }

  const pos = await popupPosition(tab, height)
  if (pos) {
    opts.left = pos.left
    opts.top = pos.top
  }

  return chrome.windows.create(opts)
}

// Place the popup near the cursor, falling back to the centre of the browser
// window. Clamps to the parent window so it never lands off-screen.
async function popupPosition(tab, height) {
  try {
    const win = tab ? await chrome.windows.get(tab.windowId) : null

    if (lastClick.cursor) {
      let left = Math.round(lastClick.cursor.x - POPUP_WIDTH / 2)
      let top = Math.round(lastClick.cursor.y + 12)
      if (win) {
        const maxLeft = win.left + win.width - POPUP_WIDTH
        const maxTop = win.top + win.height - height
        left = Math.min(Math.max(left, win.left), Math.max(win.left, maxLeft))
        top = Math.min(Math.max(top, win.top), Math.max(win.top, maxTop))
      } else {
        left = Math.max(0, left)
        top = Math.max(0, top)
      }
      return { left, top }
    }

    if (win) {
      return {
        left: Math.round(win.left + (win.width - POPUP_WIDTH) / 2),
        top: Math.round(win.top + (win.height - height) / 2),
      }
    }
  } catch {
    // Window query failed — let the browser pick a default position.
  }
  return null
}

globalThis.NekoBooruCapture = {
  OVERLAY_PLAYER_PAGES,
  rememberClick,
  lastClick: () => lastClick,
  askPage,
  openPopup,
  cacheXMedia,
  capturedXMedia,
  xAttachmentForClick,
  resolvePbsOriginalUrl,
  resolveXStatusUrlFromTab,
}
