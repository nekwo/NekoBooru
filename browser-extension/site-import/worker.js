// Service worker: the one-click site imports - sanitizing a content script's
// import job and keeping one import window per post.
//
// Adds the folder's worker entry, openImport, to NekoBooruSiteImport.

const SITE_IMPORT_JOB_PREFIX = 'nekobooruSiteImportJob:'

function sanitizeSiteImportJob(raw, senderUrl) {
  const sender = new URL(senderUrl)
  const job = raw && typeof raw === 'object' ? raw : {}
  if (job.kind === 'pixiv') {
    if (sender.hostname !== 'pixiv.net' && !sender.hostname.endsWith('.pixiv.net')) {
      throw new Error('Pixiv imports can only start from a Pixiv artwork page.')
    }
    const artworkId = sender.pathname.match(/\/artworks\/(\d+)/)?.[1] || ''
    if (!artworkId || String(job.artworkId) !== artworkId) throw new Error('Pixiv artwork ID mismatch.')
    const media = (Array.isArray(job.media) ? job.media : []).slice(0, 200).map((item, index) => {
      const url = new URL(item?.url || '')
      if (url.protocol !== 'https:' || (url.hostname !== 'pximg.net' && !url.hostname.endsWith('.pximg.net'))) {
        throw new Error(`Pixiv page ${index + 1} did not provide a trusted original URL.`)
      }
      const type = item?.type === 'ugoira' ? 'ugoira' : 'image'
      const frames = type === 'ugoira' ? (Array.isArray(item.frames) ? item.frames : []).slice(0, 2000).map((frame) => {
        const file = String(frame?.file || '')
        const delay = Math.round(Number(frame?.delay))
        if (!/^[^\\/]+\.(?:jpe?g|png)$/i.test(file) || !Number.isFinite(delay) || delay < 1 || delay > 60000) {
          throw new Error('Pixiv returned invalid animation frame data.')
        }
        return { file, delay }
      }) : []
      if (type === 'ugoira' && (!url.pathname.toLowerCase().endsWith('.zip') || !frames.length)) {
        throw new Error('Pixiv returned incomplete animation data.')
      }
      return {
        ...item,
        type,
        url: url.href,
        frames,
        tags: (item.tags || []).map(String).filter(Boolean).slice(0, 500),
        tagCategories: item.tagCategories || {},
        tagDisplayNames: item.tagDisplayNames || {},
      }
    })
    if (!media.length) throw new Error('Pixiv returned no original pages.')
    return {
      kind: 'pixiv', artworkId, media,
      title: String(job.title || `Pixiv ${artworkId}`).slice(0, 300),
      artist: String(job.artist || '').slice(0, 200),
      canonicalUrl: `https://www.pixiv.net/en/artworks/${artworkId}`,
      groupTag: `pixiv_${artworkId}`,
      isUgoira: media.some((item) => item.type === 'ugoira'),
    }
  }
  if (job.kind === 'gelbooru') {
    const senderHost = sender.hostname.toLowerCase()
    if (senderHost !== 'gelbooru.com' && !senderHost.endsWith('.gelbooru.com')) {
      throw new Error('Gelbooru imports can only start from Gelbooru.')
    }
    const senderId = sender.searchParams.get('page') === 'post' ? sender.searchParams.get('id') : ''
    if (!/^\d+$/.test(senderId || '') || String(job.postId) !== senderId) {
      throw new Error('Gelbooru post ID mismatch.')
    }
    return {
      kind: 'gelbooru', postId: senderId,
      title: `Gelbooru #${senderId}`,
      pageUrl: `https://gelbooru.com/index.php?page=post&s=view&id=${senderId}`,
      fallbackOriginalUrl: String(job.fallbackOriginalUrl || ''),
      groupTag: `gelbooru_${senderId}`,
    }
  }
  if (job.kind === 'safebooru') {
    if (sender.hostname.replace(/^www\./, '') !== 'safebooru.org') {
      throw new Error('Safebooru imports can only start from Safebooru.')
    }
    return NekoBooruSiteImport.sanitizeSafebooruImportJob(job, sender.href)
  }
  if (job.kind === 'gelbooru_search') {
    if (!NekoBooruSiteImport.isGelbooruHost(sender.hostname)) {
      throw new Error('Gelbooru imports can only start from Gelbooru.')
    }
    return NekoBooruSiteImport.sanitizeGelbooruSearchImportJob(job, sender.href)
  }
  if (job.kind === 'danbooru_search') {
    if (!NekoBooruSiteImport.isDanbooruHost(sender.hostname)) {
      throw new Error('Danbooru imports can only start from Danbooru.')
    }
    return NekoBooruSiteImport.sanitizeDanbooruSearchImportJob(job, sender.href)
  }
  if (job.kind === 'danbooru') {
    if (!NekoBooruSiteImport.isDanbooruHost(sender.hostname)) {
      throw new Error('Danbooru imports can only start from Danbooru.')
    }
    return NekoBooruSiteImport.sanitizeDanbooruImportJob(job, sender.href)
  }
  if (job.kind === 'sankaku') {
    if (!NekoBooruSiteImport.isSankakuHost(sender.hostname)) {
      throw new Error('Sankaku imports can only start from Sankaku.')
    }
    return NekoBooruSiteImport.sanitizeSankakuImportJob(job, sender.href)
  }
  if (job.kind === 'nekobooru') return NekoBooruSiteImportNekobooru.nekobooruImportJob(job, sender.href)
  throw new Error('Unsupported site import request.')
}

const SITE_IMPORT_WINDOWS_KEY = 'nekobooruSiteImportWindows'
// Imports whose window is being opened right now, so two quick clicks (the
// cat and the Actions link) cannot both get past the check in openSiteImport.
const openingSiteImports = new Set()

function siteImportPostKey(job) {
  return `${job?.kind || ''}:${job?.address || ''}:${job?.postId || job?.artworkId || ''}`
}

// Session storage survives the service worker sleeping, and is cleared with
// the browser session - exactly as long as an import window can exist.
async function siteImportWindows() {
  try {
    return (await chrome.storage.session.get(SITE_IMPORT_WINDOWS_KEY))[SITE_IMPORT_WINDOWS_KEY] || {}
  } catch {
    return {}
  }
}

async function saveSiteImportWindows(windows) {
  try {
    await chrome.storage.session.set({ [SITE_IMPORT_WINDOWS_KEY]: windows })
  } catch {
    // No session storage: duplicates are still refused by the backend.
  }
}

async function rememberSiteImportWindow(postKey, windowId) {
  if (!Number.isInteger(windowId)) return
  const windows = await siteImportWindows()
  windows[postKey] = windowId
  await saveSiteImportWindows(windows)
}

async function focusSiteImportWindow(postKey) {
  const windows = await siteImportWindows()
  const windowId = windows[postKey]
  if (!Number.isInteger(windowId)) return false
  try {
    await chrome.windows.update(windowId, { focused: true, drawAttention: true })
    return true
  } catch {
    // Closed since; forget it and open a fresh one.
    delete windows[postKey]
    await saveSiteImportWindows(windows)
    return false
  }
}

chrome.windows.onRemoved.addListener(async (windowId) => {
  const windows = await siteImportWindows()
  const keys = Object.keys(windows).filter((key) => windows[key] === windowId)
  if (!keys.length) return
  keys.forEach((key) => delete windows[key])
  await saveSiteImportWindows(windows)
})

// One import window per post: a second click brings the running one forward
// instead of downloading the same original again.
async function openSiteImport(rawJob, tab) {
  const job = sanitizeSiteImportJob(rawJob, tab?.url || '')
  const postKey = siteImportPostKey(job)
  if (openingSiteImports.has(postKey) || await focusSiteImportWindow(postKey)) {
    return { ok: true, alreadyOpen: true }
  }
  openingSiteImports.add(postKey)
  try {
    const key = SITE_IMPORT_JOB_PREFIX + crypto.randomUUID()
    await chrome.storage.local.set({ [key]: { ...job, createdAt: Date.now() } })
    const win = await NekoBooruCapture.openPopup('site-import/site-import.html', new URLSearchParams({ job: key }), tab)
    await rememberSiteImportWindow(postKey, win?.id)
  } finally {
    openingSiteImports.delete(postKey)
  }
  return { ok: true }
}

NekoBooruSiteImport.openImport = openSiteImport
