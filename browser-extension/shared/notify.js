// A system notification from the extension. Best effort: the OS may mute it,
// so whatever matters is also shown on the page.
;(function installNotify(root) {
  function notify(title, message) {
    try {
      chrome.notifications.create({
        type: 'basic',
        iconUrl: chrome.runtime.getURL('icons/icon48.png'),
        title,
        message,
      })
    } catch {
      // Nothing to fall back to.
    }
  }

  root.NekoBooruNotify = { notify }
})(globalThis)
