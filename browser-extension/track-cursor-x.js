// Content script, part of track-cursor.js: X/Twitter - the media capture
// bridge from x-media-capture.js, resolving a post's media, and the
// NekoBooru button injected into each post's action bar.
//
// Plain script sharing the content script's scope; listed before
// track-cursor.js in manifest.json and in background.js's re-injection.

function isXHost() {
  return /(^|\.)x\.com$|(^|\.)twitter\.com$/.test(location.hostname.toLowerCase())
}

function normalizedStatusUrl(raw) {
  if (!raw || !isXHost()) return ''
  try {
    const url = new URL(raw, location.origin)
    const host = url.hostname.toLowerCase()
    if (!/(^|\.)x\.com$|(^|\.)twitter\.com$/.test(host)) return ''
    if (!/\/status\/\d+/.test(url.pathname)) return ''
    url.search = ''
    url.hash = ''
    return url.href
  } catch {
    return ''
  }
}

function tweetIdFromUrl(raw) {
  const url = normalizedStatusUrl(raw)
  return url.match(/\/status\/(\d+)/)?.[1] || ''
}

function tweetUsernameFromUrl(raw) {
  const url = normalizedStatusUrl(raw)
  return url.match(/\/([^/]+)\/status\/\d+/)?.[1] || ''
}

// /status/<id>/photo/<n> (stills) and /status/<id>/video/<n> (videos) are both
// 1-based and both map onto the same 0-based attachment index.
function xMediaIndexFromUrl(raw) {
  const url = normalizedStatusUrl(raw)
  const match = url.match(/\/(?:photo|video)\/(\d+)/)
  if (!match) return null
  const index = Number.parseInt(match[1], 10)
  return Number.isFinite(index) && index > 0 ? index - 1 : null
}

// A tweet's timestamp link is always the bare status URL, so a status URL read
// off the page loses the attachment the reader opened. Restore it from the
// address bar when both point at the same tweet.
function withLocationMediaIndex(statusUrl) {
  if (!statusUrl || xMediaIndexFromUrl(statusUrl) !== null) return statusUrl
  const current = normalizedStatusUrl(location.href)
  if (!current || tweetIdFromUrl(current) !== tweetIdFromUrl(statusUrl)) return statusUrl
  const suffix = new URL(current).pathname.match(/\/(?:photo|video)\/\d+/)?.[0]
  if (!suffix) return statusUrl
  const url = new URL(statusUrl)
  url.pathname = url.pathname.replace(/\/+$/, '') + suffix
  return url.href
}

// X posts are <article>s. The old layout tagged them data-testid="tweet"; the
// 2026 rewrite dropped every data-testid, so a bare <article> is the post. A
// quoted post is an <article> nested inside its quoter's.
const X_POST_SELECTOR = 'article'

function xPostArticle(element) {
  return element?.closest?.(X_POST_SELECTOR) || null
}

function bareStatusUrl(raw) {
  const url = normalizedStatusUrl(raw)
  return url.match(/^.*?\/status\/\d+/)?.[0] || ''
}

// The post's own status link: the timestamp when there is one, else the first
// status link that is not inside a quoted post. Bare, so a /photo/<n> media link
// does not stand in for the post itself.
function statusUrlFromArticle(article) {
  if (!article) return ''
  const own = Array.from(article.querySelectorAll('a[href*="/status/"]'))
    .filter((link) => xPostArticle(link) === article)
  const timeLink = own.find((link) => link.querySelector('time'))
  const statusLink = timeLink || own[0]
  return withLocationMediaIndex(bareStatusUrl(statusLink?.getAttribute('href') || statusLink?.href || ''))
}

function normalizeCapturedMediaUrl(raw, type) {
  if (!raw) return ''
  try {
    const url = new URL(raw, location.origin)
    const host = url.hostname.toLowerCase()
    if (host === 'pbs.twimg.com' && url.pathname.includes('/media/')) {
      const inferredFormat = url.pathname.match(/\.([a-z0-9]+)$/i)?.[1]?.toLowerCase()
      if (!url.searchParams.has('format') && inferredFormat) url.searchParams.set('format', inferredFormat)
      // name=orig answers only in the upload's own format (jpg or png); webp
      // 404s as orig, while 4096x4096 is full size in any format.
      const format = url.searchParams.get('format')?.toLowerCase()
      if (format) url.searchParams.set('name', format === 'jpg' || format === 'png' ? 'orig' : '4096x4096')
      url.hash = ''
      return url.href
    }
    if (host.endsWith('video.twimg.com')) {
      url.hash = ''
      return url.href
    }
    if (type === 'image' || type === 'video') return url.href
  } catch {
    // ignore malformed media URLs
  }
  return ''
}

function bestVideoVariant(variants = []) {
  return variants
    .filter((variant) => variant?.url && (!variant.content_type || variant.content_type === 'video/mp4'))
    .sort((a, b) => (b.bitrate || 0) - (a.bitrate || 0))[0]
}

function mediaFromLegacyTweet(tweetId, legacy = {}) {
  const mediaList = legacy.extended_entities?.media || legacy.entities?.media || []
  return mediaList.map((media, index) => {
    if (media.type === 'photo') {
      return {
        type: 'image',
        url: normalizeCapturedMediaUrl(media.media_url_https || media.media_url, 'image'),
        index,
      }
    }
    const variant = bestVideoVariant(media.video_info?.variants || [])
    if (variant?.url) {
      return {
        type: 'video',
        url: normalizeCapturedMediaUrl(variant.url, 'video'),
        index,
      }
    }
    return null
  }).filter((media) => media?.url && tweetId)
}

function collectTweetMedia(node, entries = new Map()) {
  if (!node || typeof node !== 'object') return entries

  const tweetId = String(node.rest_id || node.id_str || node.id || '')
  const legacy = node.legacy && typeof node.legacy === 'object' ? node.legacy : node
  const medias = mediaFromLegacyTweet(tweetId, legacy)
  if (tweetId && medias.length) {
    const old = entries.get(tweetId) || []
    const seen = new Set(old.map((media) => media.url))
    for (const media of medias) {
      if (!seen.has(media.url)) {
        old.push(media)
        seen.add(media.url)
      }
    }
    entries.set(tweetId, old)
  }

  if (Array.isArray(node)) {
    for (const item of node) collectTweetMedia(item, entries)
  } else {
    for (const value of Object.values(node)) collectTweetMedia(value, entries)
  }
  return entries
}

function installXMediaCaptureBridge() {
  if (!isXHost() || window.top !== window) return
  document.addEventListener('nekobooru:x-media-response', (event) => {
    const body = event?.detail?.body
    if (typeof body !== 'string' || !body) return
    try {
      const parsed = JSON.parse(body)
      const entries = [...collectTweetMedia(parsed).entries()].map(([tweetId, media]) => ({ tweetId, media }))
      if (!entries.length) return
      chrome.runtime.sendMessage({
        type: 'nekobooru-x-media-cache',
        entries,
      })
    } catch {
      // X response shapes change often; ignore unparseable captures.
    }
  })
  document.addEventListener('nekobooru:x-video-playlist', (event) => {
    const { url, mediaId } = event?.detail || {}
    if (typeof url === 'string' && /^\d+$/.test(String(mediaId || ''))) cachePlaylistForTweet(url, String(mediaId))
  })
}

// The player names the media, not the tweet. Its <video> poster is a thumbnail
// under the same media id (pbs.twimg.com/amplify_video_thumb/<id>/...), which
// leads to the post around it. The player may request the playlist a moment
// before it sets the poster, so look again briefly before giving up.
function cachePlaylistForTweet(url, mediaId, attempt = 0) {
  const video = Array.from(document.querySelectorAll('video'))
    .find((element) => (element.poster || '').includes(`/${mediaId}/`))
  const tweetId = video ? tweetIdFromUrl(statusUrlFromArticle(xPostArticle(video))) : ''
  if (!tweetId) {
    if (attempt < 5) setTimeout(() => cachePlaylistForTweet(url, mediaId, attempt + 1), 500)
    return
  }
  try {
    chrome.runtime.sendMessage({
      type: 'nekobooru-x-media-cache',
      entries: [{ tweetId, media: [{ type: 'video', url, index: null, hls: true }] }],
    })
  } catch {
    // Extension context may be reloading; the next playback captures it again.
  }
}

function statusUrlFromStack(stack) {
  if (!isXHost()) return ''
  // The new layout lays an empty "View media" link (/status/<id>/photo/<n>)
  // over each attachment; it names the exact attachment under the pointer.
  for (const el of stack) {
    if (el?.matches?.('a[href*="/photo/"], a[href*="/video/"]')) {
      const url = normalizedStatusUrl(el.getAttribute('href') || '')
      if (url) return url
    }
  }
  for (const el of stack) {
    const url = statusUrlFromArticle(xPostArticle(el))
    if (url) return url
  }
  return ''
}

function pointInRect(element, x, y) {
  const rect = element.getBoundingClientRect()
  return x >= rect.left && x <= rect.right && y >= rect.top && y <= rect.bottom
}

// X's 2026 layout parks every photo inside an `inert` subtree under an empty
// "View media" link. Inert content is never hit-tested, so Chrome opens a link
// menu over a photo (no "Download to NekoBooru", no reverse search) and
// elementsFromPoint never reports the <img>. For one contextmenu dispatch, let
// the pointer through to the photo: Chrome hit-tests again after the event to
// build its menu, and so finds the image. Everything is put back on the next
// task, once the menu has been built. Returns the exposed <img>, or null.
function exposeXPhotoUnderPointer(stack, x, y) {
  if (!isXHost()) return null
  const article = stack.find((el) => el.matches?.(X_POST_SELECTOR))
  if (!article) return null
  const covering = stack.slice(0, stack.indexOf(article))
  let img = null
  for (const el of covering) {
    img = Array.from(el.querySelectorAll('img'))
      .find((candidate) => normalizedXImageUrl(candidate.currentSrc || candidate.src) && pointInRect(candidate, x, y))
    if (img) break
  }
  if (!img) return null

  const restore = []
  for (const el of covering) {
    if (el.contains(img)) break
    const previous = el.style.getPropertyValue('pointer-events')
    const priority = el.style.getPropertyPriority('pointer-events')
    el.style.setProperty('pointer-events', 'none', 'important')
    restore.push(() => {
      if (previous) el.style.setProperty('pointer-events', previous, priority)
      else el.style.removeProperty('pointer-events')
    })
  }
  for (let node = img; node && node !== article; node = node.parentElement) {
    if (!node.hasAttribute('inert')) continue
    node.removeAttribute('inert')
    restore.push(() => node.setAttribute('inert', ''))
  }
  setTimeout(() => restore.forEach((undo) => undo()), 0)
  return img
}

function normalizedXImageUrl(raw) {
  if (!raw) return ''
  try {
    const url = new URL(raw, location.origin)
    const host = url.hostname.toLowerCase()
    if (host !== 'pbs.twimg.com') return ''
    if (!url.pathname.includes('/media/')) return ''
    const inferredFormat = url.pathname.match(/\.([a-z0-9]+)$/i)?.[1]?.toLowerCase()
    if (!url.searchParams.has('format') && inferredFormat) url.searchParams.set('format', inferredFormat)
    const format = url.searchParams.get('format')?.toLowerCase()
    if (format) url.searchParams.set('name', format === 'jpg' || format === 'png' ? 'orig' : '4096x4096')
    url.hash = ''
    return url.href
  } catch {
    return ''
  }
}

function imageUrlFromArticle(article) {
  return imageCandidateFromArticle(article)?.src || ''
}

// The old layout wrapped media in its /photo/<n> link; the new one lays that
// link over the media as a sibling of one of its ancestors.
function mediaLinkFor(article, element) {
  const wrapping = element?.closest?.('a[href*="/status/"]')
  if (wrapping) return wrapping
  for (let node = element?.parentElement; node && node !== article; node = node.parentElement) {
    const overlay = node.querySelector(':scope > a[href*="/photo/"], :scope > a[href*="/video/"]')
    if (overlay) return overlay
  }
  return null
}

function statusUrlForMediaElement(article, element) {
  const mediaLink = mediaLinkFor(article, element)
  const mediaStatusUrl = normalizedStatusUrl(mediaLink?.getAttribute('href') || mediaLink?.href || '')
  if (mediaStatusUrl) return withLocationMediaIndex(mediaStatusUrl)

  const nestedArticle = xPostArticle(element)
  const nestedStatusUrl = nestedArticle && nestedArticle !== article ? statusUrlFromArticle(nestedArticle) : ''
  return nestedStatusUrl || statusUrlFromArticle(article)
}

// A post's own attachments before a quoted post's, so the button on a quote
// post downloads what the quoter posted.
function ownMediaFirst(article, elements) {
  const own = elements.filter((el) => xPostArticle(el) === article)
  return own.length ? own : elements
}

function imageCandidateFromArticle(article) {
  if (!article) return null
  const candidates = ownMediaFirst(article, Array.from(article.querySelectorAll('img')).filter((img) => normalizedXImageUrl(img.currentSrc || img.src)))
    .map((img) => {
      const src = normalizedXImageUrl(img.currentSrc || img.src)
      if (!src) return null
      const area = (img.naturalWidth || img.clientWidth || 0) * (img.naturalHeight || img.clientHeight || 0)
      return { src, area, statusUrl: statusUrlForMediaElement(article, img), own: xPostArticle(img) === article }
    })
    .filter(Boolean)
    .sort((a, b) => b.area - a.area)
  return candidates[0] || null
}

function videoCandidateFromArticle(article) {
  if (!article) return null
  const selectors = '[data-testid="videoPlayer"], [data-testid="playButton"], [data-testid="videoComponent"], video'
  const player = ownMediaFirst(article, Array.from(article.querySelectorAll(selectors)))[0]
  if (!player) return null
  const statusUrl = statusUrlForMediaElement(article, player)
  return statusUrl ? { statusUrl, own: xPostArticle(player) === article } : null
}

function hasUploadableXMedia(article) {
  return Boolean(videoCandidateFromArticle(article) || imageCandidateFromArticle(article))
}

function uploadTargetFromArticle(article) {
  const statusUrl = statusUrlFromArticle(article)
  if (!statusUrl) return null

  const video = videoCandidateFromArticle(article)
  const image = imageCandidateFromArticle(article)
  // A photo of the post's own beats a video in the post it quotes.
  if (video && (video.own || !image?.own)) {
    return {
      src: video.statusUrl,
      page: video.statusUrl,
      mediaType: 'video',
      fetch: 'link',
      xTweetId: tweetIdFromUrl(video.statusUrl),
      xTweetUsername: tweetUsernameFromUrl(video.statusUrl),
    }
  }

  if (image) {
    return {
      src: image.src,
      page: image.statusUrl || statusUrl,
      mediaType: 'image',
      fetch: 'direct',
      xTweetId: tweetIdFromUrl(image.statusUrl || statusUrl),
      xTweetUsername: tweetUsernameFromUrl(image.statusUrl || statusUrl),
      xMediaIndex: xMediaIndexFromUrl(image.statusUrl || statusUrl),
    }
  }

  return null
}

function installXButtonStyle() {
  if (document.getElementById('nekobooru-x-button-style')) return
  const style = document.createElement('style')
  style.id = 'nekobooru-x-button-style'
  style.textContent = `
    /* Match X's native action buttons: a 1.25em icon (== 18.75px at the 15px
       font base) centred in a ~34.75px round hit area, so our button is the
       same size and sits in line with reply/retweet/like/share. */
    .nekobooru-x-download {
      appearance: none;
      background: transparent;
      border: 0;
      border-radius: 999px;
      box-sizing: border-box;
      color: rgb(113, 118, 123);
      cursor: pointer;
      display: inline-flex;
      align-items: center;
      justify-content: center;
      font-size: 15px;
      line-height: 1;
      height: 34.75px;
      width: 34.75px;
      min-width: 34.75px;
      margin-left: 12px;
      padding: 0;
      transition: background-color 120ms ease, color 120ms ease;
      vertical-align: middle;
    }
    .nekobooru-x-download-native-shell {
      align-items: center;
      display: inline-flex;
      justify-content: center;
    }
    .nekobooru-x-download-native-shell .nekobooru-x-download {
      margin-left: 0;
    }
    .nekobooru-x-download-inline {
      margin-left: 4px;
    }
    .nekobooru-x-download svg {
      display: block;
      height: 1.25em;
      width: 1.25em;
      stroke: currentColor;
    }
    .nekobooru-x-download:hover {
      background: rgba(29, 155, 240, 0.12);
      color: rgb(29, 155, 240);
    }
    /* The share action's slot can lay its children out stacked/wrapped; force a
       single inline row so our button sits to the right of the share icon. */
    .nekobooru-x-slot {
      display: flex !important;
      flex-direction: row !important;
      flex-wrap: nowrap !important;
      align-items: center !important;
      width: auto !important;
    }
  `
  document.documentElement.appendChild(style)
}

function nativeActionShell(actionGroup, innerButton) {
  const sampleButton = actionGroup.querySelector('[data-testid="reply"], [data-testid="retweet"], [data-testid="like"], [data-engagement-action] a, [data-engagement-action] button, [role="button"], button, a')
  if (!sampleButton) return innerButton

  let shell = sampleButton
  while (shell.parentElement && shell.parentElement !== actionGroup) {
    shell = shell.parentElement
  }
  if (!shell || shell === actionGroup) return innerButton

  const clonedShell = shell.cloneNode(false)
  clonedShell.classList.add('nekobooru-x-download-native-shell')
  clonedShell.removeAttribute('data-testid')
  clonedShell.removeAttribute('data-engagement-action')
  clonedShell.removeAttribute('aria-label')
  clonedShell.removeAttribute('role')
  clonedShell.removeAttribute('tabindex')
  clonedShell.appendChild(innerButton)
  return clonedShell
}

function openUploadForTarget(target) {
  if (!target?.src) return
  try {
    const message = {
      type: 'nekobooru-open-upload',
      src: target.src,
      page: target.page || target.src,
      mediaType: target.mediaType || 'image',
      fetch: target.fetch || 'direct',
      xTweetId: target.xTweetId || tweetIdFromUrl(target.page || target.src),
      xTweetUsername: target.xTweetUsername || tweetUsernameFromUrl(target.page || target.src),
    }
    const xMediaIndex = Number.isInteger(target.xMediaIndex)
      ? target.xMediaIndex
      : xMediaIndexFromUrl(target.page || target.src)
    if (Number.isInteger(xMediaIndex)) message.xMediaIndex = xMediaIndex
    chrome.runtime.sendMessage(message)
      .then((response) => {
        if (response && !response.ok) reportXButtonFailure(`Could not open the upload window: ${response.error}`)
      })
      .catch(() => {})
  } catch {
    reportXButtonFailure('The NekoBooru extension was reloaded since this tab opened. Reload the tab and try again.')
  }
}

// The reader just clicked, so answer in the page: a system notification can be
// muted by the OS and would leave the button looking dead again.
function reportXButtonFailure(message) {
  alert(`NekoBooru: ${message}`)
}

function injectXButton(article) {
  if (!article) return
  const existing = article.querySelector('.nekobooru-x-download, .nekobooru-x-download-native-shell')
  const hasMedia = hasUploadableXMedia(article)
  if (existing && !hasMedia) existing.remove()
  if (existing || !hasMedia) return

  const actionGroups = Array.from(article.querySelectorAll('[role="group"]'))
    .filter((group) => xPostArticle(group) === article)
  const actionGroup = actionGroups.find((group) => group.querySelector('[data-engagement-action]'))
    || actionGroups.find((group) => group.querySelector('[data-testid="reply"], [role="button"], button, a'))
  if (!actionGroup) return

  const button = document.createElement('button')
  button.type = 'button'
  button.className = 'nekobooru-x-download'
  button.title = 'Download to NekoBooru'
  button.setAttribute('aria-label', 'Download to NekoBooru')
  button.innerHTML = `
    <svg viewBox="0 0 24 24" aria-hidden="true" fill="none" stroke-width="2.15" stroke-linecap="round" stroke-linejoin="round">
      <path d="M12.1 3.4v11.2m0 0-4.8-4.45m4.8 4.45 4.65-4.45"></path>
      <path d="M4.9 14.7v2.75c0 1.45 1.05 2.55 2.45 2.55h9.35c1.4 0 2.45-1.1 2.45-2.55V14.7"></path>
    </svg>
  `
  button.addEventListener('click', (e) => {
    e.preventDefault()
    e.stopPropagation()
    const target = uploadTargetFromArticle(article)
    if (target) {
      openUploadForTarget(target)
      return
    }
    // Say why instead of leaving a button that does nothing.
    const statusUrl = statusUrlFromArticle(article)
    reportXButtonFailure(statusUrl
      ? `Found post ${statusUrl}, but no video or photo in it that can be downloaded.`
      : 'Could not find this post\'s link, so there is nothing to download.')
  })

  // The 2026 layout groups bookmark and share in a right-hand cluster; the
  // button joins that cluster, after share, rather than trailing the bar.
  const share = actionGroup.querySelector('[data-engagement-action="share"]')
  if (share?.parentElement && share.parentElement !== actionGroup) {
    button.classList.add('nekobooru-x-download-inline')
    share.after(button)
    return
  }
  actionGroup.appendChild(nativeActionShell(actionGroup, button))
}

function scanXPosts(root = document) {
  if (!isXHost()) return
  installXButtonStyle()
  const article = root.matches?.(X_POST_SELECTOR) ? root : xPostArticle(root)
  if (article) injectXButton(article)
  root.querySelectorAll?.(X_POST_SELECTOR).forEach(injectXButton)
}

function setupXPostButtons() {
  if (!isXHost() || window.top !== window) return

  const start = () => {
    scanXPosts()
    const target = document.body || document.documentElement
    if (!target) return
    const observer = new MutationObserver((mutations) => {
      for (const mutation of mutations) {
        for (const node of mutation.addedNodes) {
          if (node.nodeType === Node.ELEMENT_NODE) scanXPosts(node)
        }
        // X re-renders an action bar in place (hydration), dropping the button
        // without adding anything; put it back.
        for (const node of mutation.removedNodes) {
          if (node.nodeType === Node.ELEMENT_NODE && node.matches('.nekobooru-x-download, .nekobooru-x-download-native-shell')) {
            scanXPosts(mutation.target)
          }
        }
      }
    })
    observer.observe(target, { childList: true, subtree: true })
  }

  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', start, { once: true })
  } else {
    start()
  }
}
