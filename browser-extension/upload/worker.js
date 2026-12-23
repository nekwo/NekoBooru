// Service worker: "Download to NekoBooru" - its menu items, and opening the
// upload popup from a right-click or from a button on a page. And the window that
// lends one upload the reader's sign-in to a video site. The folder's door in the
// worker, NekoBooruUpload, is at the end of this file.

const SIGN_IN_HEIGHT = 560

const MENU_ID = 'nekobooru-upload'
// Same title as MENU_ID so the two read as a single "Download to NekoBooru"
// entry. This one covers the page context on overlay players (X mid-playback),
// where the right-click never lands on the <video> itself.
const DOWNLOAD_PAGE_ID = 'nekobooru-upload-page'
// Pages that get the page-context download entry: the overlay players,
// plus trace.moe, whose result player sits under its own overlay divs. There
// the handler grabs the clip track-cursor.js found under the pointer.
const DOWNLOAD_PAGE_PATTERNS = [
  ...NekoBooruCapture.OVERLAY_PLAYER_PAGES,
  '*://trace.moe/*',
]

function addUploadMenuItems() {
  chrome.contextMenus.create({
    id: MENU_ID,
    title: 'Download to NekoBooru',
    contexts: ['image', 'video'],
  })
  // Same label, page context, overlay players only: gives a "Download to
  // NekoBooru" entry when the right-click misses the media (X's overlay during
  // playback). The handler sends the page URL through yt-dlp.
  chrome.contextMenus.create({
    id: DOWNLOAD_PAGE_ID,
    title: 'Download to NekoBooru',
    contexts: ['page'],
    documentUrlPatterns: DOWNLOAD_PAGE_PATTERNS,
  })
}

async function openUploadFromClick(info, tab) {
  if (info.menuItemId !== MENU_ID && info.menuItemId !== DOWNLOAD_PAGE_ID) return

  const lastClick = NekoBooruCapture.lastClick()
  const pageUrl = info.pageUrl || (tab && tab.url) || ''
  const onVideoSite = NekoBooruMediaUrls.isVideoPlatformUrl(pageUrl)

  // Route to the server's yt-dlp (via the page URL) when the direct media can't
  // be grabbed: the page-context entry (no media under the click, e.g. X
  // mid-playback), or media on a video site that is — or sits over — a <video>
  // (the player, or a poster frame). Otherwise grab the element's src directly
  // (ordinary images/videos, e.g. a Reddit image).
  const overVideo = lastClick.hasVideo || info.mediaType === 'video'
  const useYtdlp = onVideoSite && (info.menuItemId === DOWNLOAD_PAGE_ID || overVideo)

  const linkedPageUrl = info.linkUrl && NekoBooruMediaUrls.isVideoPlatformUrl(info.linkUrl) ? info.linkUrl : ''
  // X's 2026 layout lays its media link beside the photo, not around it, so
  // Chrome reports no linkUrl; the post track-cursor.js found under the
  // pointer stands in for it.
  const pointedXPost = NekoBooruMediaUrls.isXUrl(pageUrl) && NekoBooruMediaUrls.tweetIdFromUrl(lastClick.postUrl) ? lastClick.postUrl : ''
  const sourcePageUrl = NekoBooruMediaUrls.withXMediaIndexPath(linkedPageUrl || pointedXPost || pageUrl, pageUrl)

  // X numbers animated GIFs /photo/<n> just like stills, so "the second photo"
  // is routinely a GIF served as an mp4. yt-dlp does honour that index, but
  // only if it survives the trip, and the tweet URL resolved off the page is
  // always the bare /status/<id>. Settling the attachment here keeps it exact
  // and skips the round trip.
  const xAttachment = onVideoSite
    ? await NekoBooruCapture.xAttachmentForClick(info, overVideo, sourcePageUrl)
    : null

  if (useYtdlp && !xAttachment) {
    const contextualPost = lastClick.postUrl && NekoBooruMediaUrls.isVideoPlatformUrl(lastClick.postUrl) ? lastClick.postUrl : ''
    const resolvedPost = NekoBooruMediaUrls.isXUrl(pageUrl)
      ? await NekoBooruCapture.resolveXStatusUrlFromTab(tab?.id, info.srcUrl || lastClick.mediaUrl)
      : ''
    // Each of these can be the tweet's bare status URL; re-attach the
    // attachment the address bar is showing so the popup keeps the index.
    const target = NekoBooruMediaUrls.withXMediaIndexPath(linkedPageUrl || resolvedPost || contextualPost || pageUrl, pageUrl)
    if (!target) return
    const params = new URLSearchParams({
      src: target,
      page: target,
      type: 'video',
      fetch: 'link', // the src is a page for the server to fetch, not media to preview
    })
    const xTweetId = NekoBooruMediaUrls.tweetIdFromUrl(target)
    if (xTweetId) params.set('xTweetId', xTweetId)
    const xTweetUsername = NekoBooruMediaUrls.tweetUsernameFromUrl(target)
    if (xTweetUsername) params.set('xTweetUsername', xTweetUsername)
    const instagramUsername = NekoBooruInstagram.instagramUsernameFromUrl(target) || lastClick.instagramUsername
    if (instagramUsername) params.set('instagramUsername', instagramUsername)
    const xMediaIndex = NekoBooruMediaUrls.xMediaIndexFromUrl(target)
    if (Number.isInteger(xMediaIndex)) params.set('xMediaIndex', String(xMediaIndex))
    if (tab?.id != null) params.set('sourceTabId', String(tab.id))
    NekoBooruCapture.openPopup('upload/upload.html', params, tab)
    return
  }

  // A page-context click that missed the media (trace.moe's overlaid player):
  // take what track-cursor.js found under the pointer, when it is a real URL.
  const underPointer = !info.srcUrl && info.menuItemId === DOWNLOAD_PAGE_ID && /^https?:/i.test(lastClick.mediaUrl)
    ? { url: lastClick.mediaUrl, type: lastClick.mediaType || 'image' }
    : null
  const srcUrl = await NekoBooruCapture.resolvePbsOriginalUrl(xAttachment?.url || info.srcUrl || underPointer?.url)
  if (!srcUrl) return
  const params = new URLSearchParams({
    src: srcUrl,
    page: sourcePageUrl,
    type: xAttachment?.type || info.mediaType || underPointer?.type || 'image',
    fetch: 'direct', // grab this src as-is; don't second-guess via yt-dlp
  })
  const xTweetId = NekoBooruMediaUrls.tweetIdFromUrl(sourcePageUrl)
  if (xTweetId) params.set('xTweetId', xTweetId)
  const xTweetUsername = NekoBooruMediaUrls.tweetUsernameFromUrl(sourcePageUrl)
  if (xTweetUsername) params.set('xTweetUsername', xTweetUsername)
  const instagramUsername = NekoBooruInstagram.instagramUsernameFromUrl(sourcePageUrl) || lastClick.instagramUsername
  if (instagramUsername) params.set('instagramUsername', instagramUsername)
  const xMediaIndex = NekoBooruMediaUrls.xMediaIndexFromUrl(sourcePageUrl)
  if (Number.isInteger(xMediaIndex)) params.set('xMediaIndex', String(xMediaIndex))
  if (tab?.id != null) params.set('sourceTabId', String(tab.id))
  NekoBooruCapture.openPopup('upload/upload.html', params, tab)
}

async function openUploadFromMessage(msg, tab) {
  const raw = msg.src || msg.page || ''
  // A post button's photo is the URL the page showed; fetch the original.
  const target = msg.fetch === 'direct' ? await NekoBooruCapture.resolvePbsOriginalUrl(raw) : raw
  if (!target) return
  const params = new URLSearchParams({
    src: target,
    page: msg.page || target,
    type: msg.mediaType || 'video',
    fetch: msg.fetch || 'link',
  })
  const xTweetId = msg.xTweetId || NekoBooruMediaUrls.tweetIdFromUrl(msg.page || target)
  if (xTweetId) params.set('xTweetId', xTweetId)
  const xTweetUsername = msg.xTweetUsername || NekoBooruMediaUrls.tweetUsernameFromUrl(msg.page || target)
  if (xTweetUsername) params.set('xTweetUsername', xTweetUsername)
  const instagramUsername = msg.instagramUsername || NekoBooruInstagram.instagramUsernameFromUrl(msg.page || target)
  if (instagramUsername) params.set('instagramUsername', instagramUsername)
  const xMediaIndex = Number.isInteger(msg.xMediaIndex)
    ? msg.xMediaIndex
    : NekoBooruMediaUrls.xMediaIndexFromUrl(msg.page || target)
  if (Number.isInteger(xMediaIndex)) params.set('xMediaIndex', String(xMediaIndex))
  if (msg.traceMoe && typeof msg.traceMoe === 'object') params.set('traceMoe', JSON.stringify(msg.traceMoe))
  NekoBooruCapture.openPopup('upload/upload.html', params, tab)
}

// The upload page asks for this window. It can say no more than which upload it is for:
// the window looks up the rest itself, and sends nothing before the reader allows it.
async function openSignIn(msg, sender) {
  const { instanceUrl } = await chrome.storage.sync.get('instanceUrl')
  // The two names of this computer are one server.
  const sameName = (url) => String(url || '').replace(/^(https?:\/\/)localhost(?=[:/]|$)/i, '$1127.0.0.1')
  if (!instanceUrl) throw new Error('Set the address of your NekoBooru in the extension’s settings first.')
  if (sender.frameId !== 0 || !NekoAuth.isOn(sameName(instanceUrl), sameName(sender.url))) {
    throw new Error(`The extension is set to ${instanceUrl}. Open NekoBooru there, or change the address in the extension’s settings.`)
  }
  if (typeof msg.jobId !== 'string' || !/^[\w-]{1,64}$/.test(msg.jobId)) throw new Error('This is no upload.')
  await NekoBooruCapture.openPopup('upload/sign-in.html', new URLSearchParams({ job: msg.jobId }), sender.tab, SIGN_IN_HEIGHT)
  return { ok: true }
}

function notifyUploadOpenFailure(error) {
  console.error('NekoBooru upload failed to open', error)
  NekoBooruNotify.notify('NekoBooru upload failed to open', String(error?.message || error).slice(0, 300))
}

globalThis.NekoBooruUpload = {
  addMenuItems: addUploadMenuItems,
  openFromClick: openUploadFromClick,
  openFromMessage: openUploadFromMessage,
  openSignIn,
  notifyOpenFailure: notifyUploadOpenFailure,
}
