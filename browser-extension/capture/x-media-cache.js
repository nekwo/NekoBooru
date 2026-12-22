// Service worker: X/Twitter media - the captured-media cache fed by
// x-media-capture.js, and resolving which post a right-clicked image or video
// belongs to.
//
// Plain script sharing the worker's scope; capture/worker.js puts what other
// folders use on NekoBooruCapture.

const X_MEDIA_CACHE_KEY = 'nekobooruXMediaCache'
const X_MEDIA_CACHE_MAX_AGE_MS = 60 * 60 * 1000
const xMediaCache = new Map()

// The original bytes of a pbs.twimg.com photo. The URL a page shows names a
// display format (webp in X's 2026 layout, sometimes jpg over a PNG upload),
// and name=orig answers only in the upload's own format, so ask for each
// original format in turn. Falls back to the full-size variant of what the
// page showed, which always exists.
async function resolvePbsOriginalUrl(raw) {
  const normalized = NekoBooruMediaUrls.normalizeUploadSrcUrl(raw)
  if (!NekoBooruMediaUrls.pbsMediaKey(normalized)) return normalized
  const url = new URL(normalized)
  const hinted = url.searchParams.get('format')?.toLowerCase()
  const formats = [...new Set([hinted, 'jpg', 'png'])].filter((format) => format === 'jpg' || format === 'png')
  for (const format of formats) {
    url.searchParams.set('format', format)
    url.searchParams.set('name', 'orig')
    try {
      const response = await fetch(url.href, { method: 'HEAD', credentials: 'include' })
      if (response.ok) return url.href
    } catch {
      // Try the next format.
    }
  }
  return normalized
}

// Entries scraped off the page know their URL but not their position in the
// tweet, so they carry a null index. Sort those last and let the dedupe keep
// the indexed copy: a null-index duplicate must never displace the real
// position a GraphQL capture recorded for the same media.
function normalizeMediaList(media = []) {
  const seen = new Set()
  return media
    .filter((item) => item?.url && (item.type === 'image' || item.type === 'video'))
    .map((item) => ({
      ...item,
      index: Number.isInteger(item.index) ? item.index : null,
      url: item.type === 'image' ? NekoBooruMediaUrls.normalizeUploadSrcUrl(item.url) : item.url,
    }))
    .sort((a, b) => (a.index ?? Number.MAX_SAFE_INTEGER) - (b.index ?? Number.MAX_SAFE_INTEGER))
    .filter((item) => {
      const key = NekoBooruMediaUrls.pbsMediaKey(item.url) || item.url
      if (seen.has(key)) return false
      seen.add(key)
      return true
    })
}

function cacheXMedia(entries = []) {
  let changed = false
  for (const entry of entries) {
    const tweetId = String(entry?.tweetId || '')
    const media = normalizeMediaList(entry?.media || [])
    if (!tweetId || !media.length) continue
    const existing = xMediaCache.get(tweetId)
    const mergedMedia = normalizeMediaList([...(existing?.media || []), ...media])
    xMediaCache.set(tweetId, {
      media: mergedMedia,
      savedAt: Date.now(),
    })
    changed = true
  }
  if (changed) persistXMediaCache()
}

function getXMedia(tweetId) {
  const cached = xMediaCache.get(String(tweetId || ''))
  if (!cached) return []
  if (Date.now() - (cached.savedAt || 0) > X_MEDIA_CACHE_MAX_AGE_MS) {
    xMediaCache.delete(String(tweetId || ''))
    persistXMediaCache()
    return []
  }
  const media = normalizeMediaList(cached.media || [])
  if (JSON.stringify(media) !== JSON.stringify(cached.media || [])) {
    xMediaCache.set(String(tweetId || ''), { ...cached, media })
    persistXMediaCache()
  }
  return media
}

async function loadXMediaCache() {
  try {
    const stored = await chrome.storage.local.get(X_MEDIA_CACHE_KEY)
    const rows = stored[X_MEDIA_CACHE_KEY] || {}
    for (const [tweetId, value] of Object.entries(rows)) {
      if (Date.now() - (value.savedAt || 0) <= X_MEDIA_CACHE_MAX_AGE_MS) {
        xMediaCache.set(tweetId, {
          ...value,
          media: normalizeMediaList(value.media || []),
        })
      }
    }
  } catch {
    // Storage may be unavailable during extension startup; cache will refill.
  }
}

// What was captured for a tweet, read back from storage when the worker has
// slept since.
async function capturedXMedia(tweetId) {
  if (!xMediaCache.has(String(tweetId || ''))) await loadXMediaCache()
  return getXMedia(tweetId)
}

function persistXMediaCache() {
  const rows = {}
  const now = Date.now()
  for (const [tweetId, value] of xMediaCache.entries()) {
    if (now - (value.savedAt || 0) <= X_MEDIA_CACHE_MAX_AGE_MS) rows[tweetId] = value
  }
  chrome.storage.local.set({ [X_MEDIA_CACHE_KEY]: rows }).catch(() => {})
}

loadXMediaCache()

function capturedXMediaFromPage(postUrl, mediaUrl, mediaType) {
  const tweetId = NekoBooruMediaUrls.tweetIdFromUrl(postUrl)
  if (!tweetId || !mediaUrl || !['image', 'video'].includes(mediaType)) return null
  try {
    const url = new URL(mediaUrl)
    const host = url.hostname.toLowerCase()
    const isImage = mediaType === 'image' && host === 'pbs.twimg.com' && url.pathname.includes('/media/')
    const isVideo = mediaType === 'video' && (host === 'video.twimg.com' || host.endsWith('.video.twimg.com'))
    if (!isImage && !isVideo) return null
    // Only /photo/<n> and /video/<n> URLs say which attachment this is. Without
    // one the position is genuinely unknown — claiming index 0 would relabel
    // the second attachment as the first.
    return { tweetId, media: [{ type: mediaType, url: url.href, index: NekoBooruMediaUrls.xMediaIndexFromUrl(postUrl) }] }
  } catch {
    return null
  }
}

// The right-clicked element itself, when it names real bytes — the most direct
// answer there is, and the one that lets a reader pick a specific attachment
// (the lightbox's thumbnail strip) without the address bar agreeing. X renders
// an animated GIF as <video src="https://video.twimg.com/tweet_video/….mp4">,
// so a click on one identifies that GIF exactly. An <img> counts only when
// nothing was playing under the pointer: over a player it is the poster frame.
function xAttachmentFromClick(info, overVideo) {
  const url = String(info?.srcUrl || '')
  if (!NekoBooruMediaUrls.isTwitterCdnMediaUrl(url)) return null
  if (info.mediaType === 'video') return { url, type: 'video' }
  if (info.mediaType === 'image' && !overVideo) return { url, type: 'image' }
  return null
}

// The attachment a /photo/<n> or /video/<n> URL names, from the tweet payload
// x-media-capture.js recorded. That payload carries X's own ordering, so it is
// the authority on which attachment is the second one.
async function capturedXAttachment(rawUrl) {
  const tweetId = NekoBooruMediaUrls.tweetIdFromUrl(rawUrl)
  const index = NekoBooruMediaUrls.xMediaIndexFromUrl(rawUrl)
  if (!tweetId || !Number.isInteger(index)) return null
  // A playlist is not bytes to grab directly; the popup hands it to yt-dlp.
  const media = (await capturedXMedia(tweetId)).filter((item) => !item.hls)
  // Fall back to the position only when no entry claims the index: a page
  // scrape can land in the cache without one.
  const found = media.find((item) => item.index === index) || media[index]
  return found?.url ? { url: found.url, type: found.type } : null
}

// The attachment a right-click means: the clicked element's own bytes, else
// the one the post's URL names.
async function xAttachmentForClick(info, overVideo, postUrl) {
  return xAttachmentFromClick(info, overVideo) || capturedXAttachment(postUrl)
}

async function resolveXStatusUrlFromTab(tabId, mediaUrl = '') {
  const id = Number(tabId)
  if (!Number.isInteger(id) || id < 0 || !chrome.scripting) return ''
  try {
    const [injected] = await chrome.scripting.executeScript({
      target: { tabId: id },
      func: findXStatusUrlForCurrentMedia,
      args: [mediaUrl],
    })
    return typeof injected?.result === 'string' ? injected.result : ''
  } catch {
    return ''
  }
}

function findXStatusUrlForCurrentMedia(mediaUrl = '') {
  const statusUrlFromArticle = (article) => {
    if (!article) return ''
    const timed = article.querySelector('a[href*="/status/"] time')?.closest('a')
    const link = timed || article.querySelector('a[href*="/status/"]')
    try {
      const url = new URL(link?.getAttribute('href') || link?.href || '', location.origin)
      return /\/status\/\d+/.test(url.pathname) ? url.href : ''
    } catch {
      return ''
    }
  }

  // Native context menus normally preserve the page's :hover chain. This
  // identifies the exact tweet even when an overlay, rather than <video>, was
  // under the pointer and the address bar still says /home.
  const hovered = Array.from(document.querySelectorAll(':hover')).reverse()
  for (const element of hovered) {
    const statusUrl = statusUrlFromArticle(element.closest?.('article'))
    if (statusUrl) return statusUrl
  }

  const videos = Array.from(document.querySelectorAll('video'))
  if (mediaUrl) {
    const exact = videos.find((video) => video.currentSrc === mediaUrl || video.src === mediaUrl)
    const statusUrl = statusUrlFromArticle(exact?.closest('article'))
    if (statusUrl) return statusUrl
  }

  // After an extension reload there is no old cursor message to consult. Pick
  // the visible player with active playback first, then the most-played player.
  const ranked = videos
    .map((video) => {
      const rect = video.getBoundingClientRect()
      const visibleWidth = Math.max(0, Math.min(innerWidth, rect.right) - Math.max(0, rect.left))
      const visibleHeight = Math.max(0, Math.min(innerHeight, rect.bottom) - Math.max(0, rect.top))
      const visibleArea = visibleWidth * visibleHeight
      // Visible area and proximity to the viewport centre are the strongest
      // fallback signals. X may autoplay another timeline video while the
      // chosen player is paused by the context menu or popup.
      const centreY = Math.max(0, Math.min(innerHeight, (rect.top + rect.bottom) / 2))
      const centreDistance = Math.abs(innerHeight / 2 - centreY)
      const score = visibleArea * 10 - centreDistance * 1_000 + (Number(video.currentTime) || 0) * 100
      return { video, score }
    })
    .filter((entry) => entry.score > 0)
    .sort((a, b) => b.score - a.score)
  return statusUrlFromArticle(ranked[0]?.video.closest('article'))
}
