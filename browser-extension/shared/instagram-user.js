// The Instagram account a post belongs to, for its instagram_user_<name> tag.
// One copy for every entry point: the content script (track-cursor.js), the
// service worker (importScripts) and the upload popup (upload.html).

;(function installInstagramUser(root) {
  // First path segments that are Instagram pages, never an account.
  const INSTAGRAM_RESERVED_PATHS = new Set([
    'p', 'reel', 'reels', 'tv', 'stories', 'explore', 'direct', 'accounts', 'about',
    'developer', 'legal', 'web', 'challenge', 'emails', 'session', 'graphql', 'api',
    'your_activity', 'privacy', 'invites', 'lite', 'directory', 'tagged',
  ])
  // What may follow /<account>/ on a page that still belongs to that account.
  const INSTAGRAM_ACCOUNT_SUBPATHS = new Set(['p', 'reel', 'reels', 'tv', 'tagged'])

  function instagramHandle(segment) {
    const handle = String(segment || '').toLowerCase()
    if (!/^[a-z0-9._]{1,30}$/.test(handle) || INSTAGRAM_RESERVED_PATHS.has(handle)) return ''
    return handle
  }

  function isInstagramUrl(raw) {
    try {
      return /(^|\.)instagram\.com$/.test(new URL(raw).hostname.toLowerCase())
    } catch {
      return false
    }
  }

  // /<account>/, /<account>/p/<code>/, /<account>/reel/<code>/ and
  // /stories/<account>/<id>/ name the account; a bare /p/<code>/ does not.
  function instagramUsernameFromUrl(raw, { profileOnly = false } = {}) {
    if (!raw || !isInstagramUrl(raw)) return ''
    const parts = new URL(raw).pathname.split('/').filter(Boolean)
    if (profileOnly) return parts.length === 1 ? instagramHandle(parts[0]) : ''
    if (parts[0] === 'stories') return instagramHandle(parts[1])
    if (parts.length === 1 || INSTAGRAM_ACCOUNT_SUBPATHS.has(parts[1])) return instagramHandle(parts[0])
    return ''
  }

  // The author of the post under the pointer: walk up from the clicked element
  // to the first ancestor holding a profile link, stopping at the post's own box
  // so a click never picks up a neighbouring post or the sidebar.
  function instagramUsernameFromElement(element, pageUrl) {
    if (!isInstagramUrl(pageUrl)) return ''
    for (let node = element; node && node.tagName !== 'BODY'; node = node.parentElement) {
      for (const link of node.querySelectorAll?.('a[href]') || []) {
        let href = ''
        try {
          href = new URL(link.getAttribute('href'), pageUrl).href
        } catch {
          continue
        }
        const handle = instagramUsernameFromUrl(href, { profileOnly: true })
        if (handle) return handle
      }
      if (node.matches?.('article, [role="dialog"], main')) break
    }
    return ''
  }

  // Instagram allows dots in a name; a tag spells them as underscores.
  function instagramUserTag(username) {
    const name = String(username || '').toLowerCase().replace(/[^a-z0-9_]+/g, '_').replace(/^_+|_+$/g, '')
    return name ? `instagram_user_${name}` : ''
  }

  const api = { instagramUsernameFromUrl, instagramUsernameFromElement, instagramUserTag }
  root.NekoBooruInstagram = api
  if (typeof module !== 'undefined' && module.exports) module.exports = api
})(globalThis)
