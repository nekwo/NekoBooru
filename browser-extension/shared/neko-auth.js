// Shared auth helper for every extension page (popups, options) and the
// background service worker. Plain script (not a module) so it works via
// <script src> in HTML pages AND importScripts() in background.js.
//
// NekoBooru instances now require a logged-in account for essentially every
// API call. A browser extension page is a different origin from the
// instance, so it never has the instance's session cookie - instead, the
// user generates a long-lived API token in the web UI (Settings >
// Account) and pastes it in here once. authFetch() attaches it as a bearer
// token; callers that used to do a plain fetch(url, opts) should do
// NekoAuth.authFetch(url, opts) instead - same signature, same Response.
//
// The token goes to the saved instance and nowhere else, whatever address
// authFetch() is given. A redirect to another server is the browser's part: it
// leaves the Authorization header out there.
(function (root) {
  // Whether an address is on that instance. As the browser reads both: a default
  // port, capitals or a slash at the end make no other server; https is another
  // one than http.
  function isOn(instanceUrl, url) {
    try {
      const { origin, pathname } = new URL(`${String(instanceUrl).trim().replace(/\/+$/, '')}/`)
      const asked = new URL(url)
      return asked.origin === origin && `${asked.pathname}/`.startsWith(pathname)
    } catch {
      return false // One of the two is no address.
    }
  }

  // The token as a header for this address; {} for any that is not on the saved instance.
  async function headersFor(url) {
    const { instanceUrl, apiToken } = await chrome.storage.sync.get(['instanceUrl', 'apiToken'])
    return apiToken && isOn(instanceUrl, url) ? { Authorization: `Bearer ${apiToken}` } : {}
  }

  async function authFetch(url, options = {}) {
    const { Authorization } = await headersFor(url)
    if (!Authorization) return fetch(url, options)
    const headers = new Headers(options.headers || {})
    if (!headers.has('Authorization')) headers.set('Authorization', Authorization)
    return fetch(url, { ...options, headers })
  }

  root.NekoAuth = { authFetch, headersFor, isOn }
})(typeof self !== 'undefined' ? self : this)
