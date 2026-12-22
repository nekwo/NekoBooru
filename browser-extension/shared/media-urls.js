// What a media or post URL says about itself: an X/Twitter post's ID, account
// and attachment, the full-size address of a photo or clip, and whether a page
// is on a video platform. The content scripts, the service worker and the
// upload popup all load this one copy. No DOM or chrome.*.
;(function installMediaUrls(root) {
  // Hosts the server can grab with yt-dlp, where the direct media often can't
  // be fetched (blob <video> srcs, poster images standing in for the video).
  // Kept in sync with the web UI and the Android app.
  const VIDEO_PLATFORMS = [
    'x.com', 'twitter.com',
    'youtube.com', 'youtu.be',
    'tiktok.com',
    'instagram.com',
    'reddit.com', 'v.redd.it',
    'redgifs.com',
    'vimeo.com',
    'twitch.tv', 'clips.twitch.tv',
    'dailymotion.com',
    'streamable.com',
  ]

  function parse(raw) {
    try {
      return new URL(raw)
    } catch {
      return null
    }
  }

  function isVideoPlatformUrl(raw) {
    const host = parse(raw)?.host.toLowerCase()
    return !!host && VIDEO_PLATFORMS.some((domain) => host === domain || host.endsWith(`.${domain}`))
  }

  function isXUrl(raw) {
    return /(^|\.)(x|twitter)\.com$/.test(parse(raw)?.hostname.toLowerCase() || '')
  }

  function tweetIdFromUrl(raw) {
    if (!isXUrl(raw)) return ''
    return parse(raw).pathname.match(/\/status\/(\d+)/)?.[1] || ''
  }

  // x.com/i/status/<id> names no account: "i" is X's own path.
  function tweetUsernameFromUrl(raw) {
    if (!isXUrl(raw)) return ''
    const username = parse(raw).pathname.match(/^\/([^/]+)\/status\/\d+/)?.[1] || ''
    return username.toLowerCase() === 'i' ? '' : username
  }

  // X addresses an individual attachment as /status/<id>/photo/<n> (stills) or
  // /status/<id>/video/<n> (videos), both 1-based. Both forms map onto the same
  // 0-based media index the captured tweet payload uses.
  function xMediaIndexFromUrl(raw) {
    if (!isXUrl(raw)) return null
    const index = Number.parseInt(parse(raw).pathname.match(/\/(?:photo|video)\/(\d+)/)?.[1], 10)
    return index > 0 ? index - 1 : null
  }

  // A tweet's canonical status URL (the timestamp link) never carries the
  // /photo/<n> the reader is actually looking at. When `reference` points at the
  // same tweet and does carry one, put it back - otherwise the attachment index
  // is lost and every download falls back to the first attachment.
  function withXMediaIndexPath(statusUrl, reference) {
    if (!statusUrl || !reference || xMediaIndexFromUrl(statusUrl) !== null) return statusUrl
    const tweetId = tweetIdFromUrl(statusUrl)
    if (!tweetId || tweetId !== tweetIdFromUrl(reference)) return statusUrl
    const suffix = parse(reference).pathname.match(/\/(?:photo|video)\/\d+/)?.[0]
    if (!suffix) return statusUrl
    const url = parse(statusUrl)
    url.pathname = url.pathname.replace(/\/+$/, '') + suffix
    return url.href
  }

  // One key per pbs.twimg.com photo whatever format or size a URL asks for; ''
  // for anything else.
  function pbsMediaKey(raw) {
    const url = parse(raw)
    if (url?.hostname.toLowerCase() !== 'pbs.twimg.com' || !url.pathname.includes('/media/')) return ''
    return url.origin + url.pathname.replace(/\.[a-z0-9]+$/i, '')
  }

  // True for media X serves straight off its CDN, which the extension can fetch
  // with the browser's own session: stills on pbs.twimg.com and the plain mp4
  // behind an animated GIF. A real X video is an MSE blob with no such URL.
  function isTwitterCdnMediaUrl(raw) {
    const host = parse(raw)?.hostname.toLowerCase() || ''
    return !!pbsMediaKey(raw) || host === 'video.twimg.com' || host.endsWith('.video.twimg.com')
  }

  // The full-size address of an X photo or a trace.moe clip; any other URL
  // comes back as it is.
  function normalizeUploadSrcUrl(raw) {
    if (!raw) return ''
    const url = parse(raw)
    if (!url) return raw
    if (pbsMediaKey(raw)) {
      const inferredFormat = url.pathname.match(/\.([a-z0-9]+)$/i)?.[1]?.toLowerCase()
      if (!url.searchParams.has('format') && inferredFormat) url.searchParams.set('format', inferredFormat)
      const format = url.searchParams.get('format')?.toLowerCase()
      // name=orig exists only in the upload's own format (jpg or png); the webp
      // X now shows everywhere 404s as orig. 4096x4096 is full size in any
      // format. The service worker finds the true original when it matters.
      if (format) url.searchParams.set('name', format === 'jpg' || format === 'png' ? 'orig' : '4096x4096')
      url.hash = ''
      return url.href
    }
    // trace.moe scene clips: ?size=l is the largest it serves.
    if (url.hostname.toLowerCase() === 'api.trace.moe' && url.pathname.startsWith('/video/')) {
      url.searchParams.set('size', 'l')
      url.searchParams.delete('mute')
      url.hash = ''
      return url.href
    }
    return raw
  }

  const api = {
    isVideoPlatformUrl,
    isXUrl,
    tweetIdFromUrl,
    tweetUsernameFromUrl,
    xMediaIndexFromUrl,
    withXMediaIndexPath,
    pbsMediaKey,
    isTwitterCdnMediaUrl,
    normalizeUploadSrcUrl,
  }
  root.NekoBooruMediaUrls = api
  if (typeof module !== 'undefined' && module.exports) module.exports = api
})(globalThis)
