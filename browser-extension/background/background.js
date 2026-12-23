// Background service worker. It only wires: each feature's own worker part
// (<folder>/worker.js) does the work, and this file builds the right-click menu
// from them and passes clicks and messages on.

importScripts(
  '/shared/neko-auth.js',
  '/shared/notify.js',
  '/shared/html-entities.js',
  '/shared/booru-tags.js',
  '/shared/booru-lookup.js',
  '/shared/booru-import-rules.js',
  '/shared/instagram-user.js',
  '/shared/media-urls.js',
  '/shared/media-files.js',
  '/capture/x-media-cache.js',
  '/capture/worker.js',
  '/reverse-search/reverse-upload-store.js',
  '/reverse-search/trace-moe-core.js',
  '/reverse-search/trace-moe-series.js',
  '/reverse-search/worker.js',
  '/boorus/public-booru.js',
  '/boorus/saved-boorus.js',
  '/boorus/worker.js',
  '/site-import/site-import-shared.js',
  '/site-import/site-import-sankaku.js',
  '/site-import/site-import-controls.js',
  '/site-import/site-import-core.js',
  '/site-import/site-import-nekobooru.js',
  '/site-import/worker.js',
  '/upload/worker.js',
  '/picker/worker.js',
)

// The settings, with the account's token among them, are for our own pages and this worker, not for
// our scripts in websites. Browsers that cannot do this for them yet leave them as they were.
chrome.storage.sync.setAccessLevel?.({ accessLevel: 'TRUSTED_CONTEXTS' })?.catch?.(() => {})

// ---------------------------------------------------------------------------
// Messages from the content scripts and the extension's pages
// ---------------------------------------------------------------------------

// These only leave something behind; nobody waits for an answer.
const NOTES = {
  'nekobooru-cursor': (msg, sender) => {
    NekoBooruCapture.rememberClick(msg, sender)
    // The menu is about to be used, so its boorus should be today's.
    NekoBooruBoorus.refreshMenu()
  },
  'nekobooru-x-media-cache': (msg) => NekoBooruCapture.cacheXMedia(msg.entries),
}

// These are answered with what the function returns, or with its error. The first may come
// from a website's tab too, where the page itself might speak in place of our script.
const REQUESTS = {
  'nekobooru-open-upload': openUpload,
  'nekobooru-open-site-import': (msg, sender) => NekoBooruSiteImport.openImport(msg.job, sender.tab),
  'nekobooru-booru-page-buttons': (msg, sender) => NekoBooruBoorus.pageButtons(sender.tab),
  'nekobooru-add-booru': (msg, sender) => NekoBooruBoorus.openAdd(sender.tab),
  'nekobooru-open-sign-in': (msg, sender) => NekoBooruUpload.openSignIn(msg, sender),
  'nekobooru-open-reverse-search': (msg, sender) => NekoBooruReverseSearch.openFromPage(msg, sender.tab),
}
const REQUESTS_OF_OUR_PAGES = {
  'nekobooru-booru-tags': async (msg) => ({
    ok: true, result: await NekoBooruBooruLookup.collectBooruTags(msg.pageUrl, msg.tabId),
  }),
  'nekobooru-trace-moe-series': async (msg) => ({
    ok: true, ...(await NekoBooruReverseSearch.lookupTraceMoeSeries(msg.titles)),
  }),
  'nekobooru-get-x-media': async (msg) => ({ ok: true, media: await NekoBooruCapture.capturedXMedia(msg.tweetId) }),
  'nekobooru-start-local-app': startLocalAppProcess,
  'nekobooru-paste-media-to-tab': (msg) => NekoBooruPicker.pasteIntoTab(msg),
}

chrome.runtime.onMessage.addListener((msg, sender, sendResponse) => {
  if (Object.hasOwn(NOTES, msg?.type)) {
    NOTES[msg.type](msg, sender)
    return
  }
  const requests = sender.url?.startsWith(chrome.runtime.getURL('')) ? { ...REQUESTS, ...REQUESTS_OF_OUR_PAGES } : REQUESTS
  if (!Object.hasOwn(requests, msg?.type)) return
  requests[msg.type](msg, sender).then(
    sendResponse,
    (error) => sendResponse({ ok: false, error: String(error?.message || error) }),
  )
  return true
})

// Answer the sender as well as notifying: the page can show the error where the
// reader is looking, even when the OS mutes the notification.
async function openUpload(msg, sender) {
  try {
    await NekoBooruUpload.openFromMessage(msg, sender.tab)
    return { ok: true }
  } catch (error) {
    NekoBooruUpload.notifyOpenFailure(error)
    throw error
  }
}

function startLocalAppProcess() {
  return new Promise((resolve) => {
    chrome.runtime.sendNativeMessage(
      'com.nekobooru.launcher',
      { command: 'start' },
      (response) => {
        const error = chrome.runtime.lastError
        if (error) {
          resolve({ ok: false, error: error.message || 'Native launcher is not installed.' })
          return
        }
        resolve({ ok: !!response?.ok, response, error: response?.error || '' })
      },
    )
  })
}

// ---------------------------------------------------------------------------
// The right-click menu
// ---------------------------------------------------------------------------

let menuCreateInProgress = false
let menuCreatePending = false

function createMenu() {
  if (menuCreateInProgress) {
    menuCreatePending = true
    return
  }
  menuCreateInProgress = true
  chrome.storage.sync.get('instanceUrl', (stored) => {
    // Remove first so re-installing / updating doesn't throw "duplicate id".
    chrome.contextMenus.removeAll(() => {
      NekoBooruUpload.addMenuItems()
      NekoBooruReverseSearch.addMenuItems(stored?.instanceUrl)
      NekoBooruPicker.addMenuItems()
      NekoBooruBoorus.addMenuItems()
      menuCreateInProgress = false
      if (menuCreatePending) {
        menuCreatePending = false
        createMenu()
      }
    })
  })
}

chrome.runtime.onInstalled.addListener(createMenu)
chrome.runtime.onStartup.addListener(createMenu)
createMenu()

// Another account or instance, or signed out: nothing of the last one stays.
chrome.storage.onChanged.addListener((changes, area) => {
  if (area !== 'sync' || !(changes.instanceUrl || changes.apiToken)) return
  NekoBooruBoorus.forget().then(createMenu)
})

// Each feature answers to its own menu items and ignores the rest.
chrome.contextMenus.onClicked.addListener((info, tab) => {
  NekoBooruReverseSearch.openFromClick(info, tab)
  // A failure here otherwise looks exactly like a menu item that does nothing.
  NekoBooruPicker.openFromClick(info, tab).catch(NekoBooruUpload.notifyOpenFailure)
  NekoBooruUpload.openFromClick(info, tab).catch(NekoBooruUpload.notifyOpenFailure)
  NekoBooruBoorus.openFromClick(info, tab)
})

// Clicking the toolbar icon opens the options page (set the instance URL).
chrome.action.onClicked.addListener(() => {
  chrome.runtime.openOptionsPage()
})
