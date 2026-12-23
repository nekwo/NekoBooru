const params = new URLSearchParams(location.search)
const jobKey = params.get('job') || ''
const els = {
  title: document.getElementById('title'),
  detail: document.getElementById('detail'),
  progressBar: document.getElementById('progress-bar'),
  status: document.getElementById('status'),
  items: document.getElementById('items'),
  openGroup: document.getElementById('open-group'),
  openOptions: document.getElementById('open-options'),
  startImport: document.getElementById('start-import'),
  libraryPlace: document.getElementById('library-place'),
}
let instanceUrl = ''
// Where the posts go and what the account may do (library-picker.js).
let libraryPicker = null
const siteImportCore = globalThis.NekoBooruSiteImport
// The post body, duplicate merge, pacing and back-off (booru-import-rules.js),
// shared with the web app's import queue.
const rules = globalThis.NekoBooruImportRules
const SITE_LABELS = {
  gelbooru: 'Gelbooru',
  gelbooru_search: 'Gelbooru',
  safebooru: 'Safebooru',
  danbooru: 'Danbooru',
  danbooru_search: 'Danbooru',
  sankaku: 'Sankaku',
}
const BATCH_KINDS = new Set(['danbooru_search', 'gelbooru_search'])
// A search page imports one post after another, never in parallel, with
// rules.DOWNLOAD_GAP_MS between downloads.

init()

async function init() {
  try {
    const stored = await chrome.storage.sync.get('instanceUrl')
    instanceUrl = String(stored.instanceUrl || '').replace(/\/+$/, '')
    if (!instanceUrl) {
      els.openOptions.classList.remove('hidden')
      els.openOptions.addEventListener('click', () => chrome.runtime.openOptionsPage())
      throw new Error('Set your NekoBooru instance URL in the extension settings first.')
    }
    const jobs = await chrome.storage.local.get(jobKey)
    const job = jobs[jobKey]
    await chrome.storage.local.remove(jobKey)
    if (!job) throw new Error('This import job expired. Click the site button again.')
    await ensureBackend()
    libraryPicker = await NekoBooruLibraryPicker.mount(els.libraryPlace, instanceUrl)
    const resolved = job.kind === 'gelbooru'
      ? await resolveGelbooru(job)
      : (job.kind === 'gelbooru_search' ? await resolveGelbooruSearch(job) : job)
    // Safebooru's API has no tag categories: Danbooru's fill in what the page left general.
    if (resolved.kind === 'safebooru') setStatus('Looking up tag categories…', 'working')
    await globalThis.NekoBooruDanbooruCategories?.applyDanbooruCategories(resolved)
    const renames = await useDanbooruNames(resolved)
    await importAll(resolved)
    await aliasSourceNames(renames)
  } catch (error) {
    setStatus(error?.message || String(error), 'error')
  }
}

async function ensureBackend() {
  if (await backendHealthy()) return
  setStatus('Starting NekoBooru…', 'working')
  try { await chrome.runtime.sendMessage({ type: 'nekobooru-start-local-app' }) } catch { /* show final error below */ }
  for (let attempt = 0; attempt < 15; attempt += 1) {
    await new Promise((resolve) => setTimeout(resolve, 1000))
    if (await backendHealthy()) return
  }
  throw new Error('NekoBooru is not running. Start or restart it, then click the import button again.')
}

async function backendHealthy() {
  try {
    const response = await NekoAuth.authFetch(`${instanceUrl}/api/health`, { cache: 'no-store' })
    return response.ok
  } catch {
    return false
  }
}

async function resolveGelbooru(job) {
  const response = await NekoAuth.authFetch(`${instanceUrl}/api/site-imports/gelbooru/${encodeURIComponent(job.postId)}`)
  const data = await response.json().catch(() => ({}))
  if (!response.ok) throw new Error(formatError(data.detail || `Gelbooru metadata failed (HTTP ${response.status}).`))
  return {
    ...job,
    title: `Gelbooru #${data.postId}`,
    canonicalUrl: data.postUrl,
    groupTag: `gelbooru_${data.postId}`,
    media: [{
      url: data.fileUrl || job.fallbackOriginalUrl,
      referer: data.referer || 'https://gelbooru.com/',
      index: 0,
      width: data.width || null,
      height: data.height || null,
      source: data.postUrl,
      tags: data.tags || [],
      tagCategories: data.tagCategories || {},
      tagDisplayNames: data.tagDisplayNames || {},
      safety: data.safety || 'safe',
    }],
  }
}

// The backend holds the Gelbooru API key, so it resolves the page's posts:
// one search call for the page plus the tag types, shared by every post.
async function resolveGelbooruSearch(job) {
  setStatus('Looking up the posts on this page…', 'working')
  const data = await api(`${instanceUrl}/api/site-imports/gelbooru-search`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ tags: job.tags || '', offset: job.offset || 0, ids: (job.ids || []).map(Number) }),
  })
  return {
    ...job,
    unavailable: (data.missing || []).map((entry) => ({ postId: String(entry.postId), reason: entry.reason || '' })),
    media: siteImportCore.gelbooruSearchMedia(data),
  }
}

// Sankaku spells qualified characters and series in full -
// honoka_(dead_or_alive) - where Danbooru, Gelbooru, and Safebooru write
// honoka_(doa). Take Danbooru's spelling so one character stays one tag.
// Best effort: if the lookup fails the Sankaku names are imported unchanged.
async function useDanbooruNames(job) {
  if (job.kind !== 'sankaku') return {}
  const media = Array.isArray(job.media) ? job.media : []
  const tags = [...new Set(media.flatMap((item) => item.tags || []))]
  const tagCategories = Object.assign({}, ...media.map((item) => item.tagCategories || {}))
  let renames = {}
  try {
    const data = await api(`${instanceUrl}/api/site-imports/danbooru-names`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ tags, tagCategories }),
    })
    renames = data.renames || {}
  } catch {
    return {}
  }
  for (const item of media) {
    item.tags = [...new Set((item.tags || []).map((tag) => renames[tag] || tag))]
    for (const [from, to] of Object.entries(renames)) {
      if (!item.tagCategories?.[from]) continue
      item.tagCategories[to] = item.tagCategories[from]
      delete item.tagCategories[from]
    }
  }
  return renames
}

// Keep the source's spelling as an alias of the Danbooru one, so typing it
// later lands on the same tag and a tag already imported under it is merged.
// It is also stored as the tag's Sankaku name, which Sankaku searches use.
async function aliasSourceNames(renames) {
  for (const [alias, target] of Object.entries(renames || {})) {
    try {
      await NekoAuth.authFetch(`${instanceUrl}/api/tag-aliases`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ alias, target, sankakuName: alias }),
      })
    } catch {
      // Already an alias, or NekoBooru went away; the post is imported either way.
    }
  }
}

async function importAll(job) {
  const allMedia = Array.isArray(job.media) ? job.media : []
  if (!allMedia.length) throw new Error('The source returned no original-resolution files.')
  els.title.textContent = job.title || 'Site import'
  const batch = BATCH_KINDS.has(job.kind)
  const siteLabel = SITE_LABELS[job.kind] || 'Gelbooru'
  const unavailable = Array.isArray(job.unavailable) ? job.unavailable : []
  const aiNote = libraryPicker.may('useAi') ? 'AI tagging enabled' : 'AI disabled'
  els.detail.textContent = job.kind === 'pixiv'
    ? (job.isUgoira
      ? `Original Pixiv animation · MP4 conversion · Pixiv tags included · ${aiNote}`
      : `${allMedia.length} original Pixiv page${allMedia.length === 1 ? '' : 's'} · Choose pages below · Pixiv tags included · ${aiNote}`)
    : batch
      ? `${allMedia.length} original ${siteLabel} file${allMedia.length === 1 ? '' : 's'} · one at a time · posts already in NekoBooru are not downloaded again · AI disabled`
        + (unavailable.length ? ` · ${unavailable.length} withheld by ${siteLabel}` : '')
      : `Original ${SITE_LABELS[job.kind] || 'Gelbooru'} file · source tags included · AI disabled`
  renderItems(allMedia, job.kind === 'pixiv')

  const media = job.kind === 'pixiv' ? await choosePixivMedia(allMedia) : allMedia

  const results = []
  let failed = 0
  let downloadedLast = false
  for (let index = 0; index < media.length; index += 1) {
    const item = media[index]
    const rowIndex = Number.isInteger(item.index) ? item.index : allMedia.indexOf(item)
    setStatus(item.type === 'ugoira'
      ? 'Downloading and converting the original animation…'
      : `Importing ${index + 1} of ${media.length} at original resolution…`, 'working')
    setItem(rowIndex, 'working', item.type === 'ugoira' ? 'Converting to MP4…' : 'Downloading original…')
    try {
      const existing = batch ? await existingImportedPost(item) : null
      if (existing) {
        setItem(rowIndex, 'working', 'Already in NekoBooru · merging tags…')
        const merged = await mergeDuplicate(job, { postId: existing.id, post: existing }, item)
        results.push(merged)
        setItem(rowIndex, 'done', merged.kept
          ? `Already in the server library · left as it is · post #${merged.id}`
          : `Already existed · not downloaded · tags merged · post #${merged.id}`)
        downloadedLast = false
      } else {
        if (batch && downloadedLast) await sleep(rules.DOWNLOAD_GAP_MS)
        const result = await importWithBackoff(job, item, rowIndex)
        downloadedLast = true
        results.push(result)
        const savedTags = job.kind === 'pixiv' && libraryPicker.may('useAi') ? 'AI tags saved' : 'source tags saved'
        setItem(rowIndex, 'done', result.kept
          ? `Already in the server library · left as it is · post #${result.id}`
          : result.duplicate
            ? `Already existed · ${savedTags} · post #${result.id}`
            : `Imported${result.library === 'server' ? ' to the server library' : ''} · ${savedTags} · post #${result.id}`)
      }
    } catch (error) {
      failed += 1
      setItem(rowIndex, 'failed', error?.message || String(error))
      // Where posts may go has changed: nothing more is sent before it was seen.
      if (await libraryPicker.refused(error?.detail)) {
        for (const rest of media.slice(index + 1)) {
          failed += 1
          setItem(Number.isInteger(rest.index) ? rest.index : allMedia.indexOf(rest), 'failed', 'Not imported')
        }
        break
      }
    }
    els.progressBar.style.width = `${Math.round(((index + 1) / media.length) * 100)}%`
  }

  if (results.length && job.groupTag) {
    const query = encodeURIComponent(job.groupTag || '')
    els.openGroup.href = `${instanceUrl}/?q=${query}`
    els.openGroup.classList.remove('hidden')
  }
  if (failed) {
    setStatus(`Finished with ${results.length} imported/already present and ${failed} failed.`, 'error')
    NekoBooruNotify.notify('NekoBooru site import finished', `${results.length} succeeded, ${failed} failed.`)
  } else {
    setStatus(`Finished: ${results.length} original file${results.length === 1 ? '' : 's'} imported or already present.`, 'success')
    NekoBooruNotify.notify('NekoBooru site import complete', `${results.length} original file${results.length === 1 ? '' : 's'} processed.`)
  }
}

function sleep(ms) {
  return new Promise((resolve) => setTimeout(resolve, ms))
}

// A post an earlier import already brought in, found by the <site>_<id> tag
// every booru import carries. Only an exact tag match counts: semantic search
// may widen the query, and a near miss must never skip a download.
async function existingImportedPost(item) {
  const idTag = item.idTag || `danbooru_${item.postId}`
  try {
    const data = await api(`${instanceUrl}/api/posts?${new URLSearchParams({ q: idTag, limit: '5' })}`)
    return (data.results || []).find((post) => (post.tags || []).includes(idTag) && rules.isInLibrary(post, libraryPicker.library())) || null
  } catch {
    return null
  }
}

// The site, its CDN or a busy NekoBooru saying "slow down" is not a failed post:
// wait and try the same file again, longer each time.
async function importWithBackoff(job, item, rowIndex) {
  for (let attempt = 0; ; attempt += 1) {
    try {
      return await importOne(job, item, (text) => setItem(rowIndex, 'working', text))
    } catch (error) {
      const delay = rules.throttleDelayMs(error, attempt)
      if (delay === null) throw error
      const text = rules.slowDownText(rules.throttledBy(error, SITE_LABELS[job.kind] || 'The site'), delay)
      setItem(rowIndex, 'working', text)
      setStatus(text, 'working')
      await sleep(delay)
    }
  }
}

function choosePixivMedia(media) {
  const inputs = Array.from(els.items.querySelectorAll('input[type="checkbox"][data-media-index]'))
  setStatus('Select the Pixiv pages to import, then start the download.', 'working')
  els.startImport.classList.remove('hidden')

  return new Promise((resolve) => {
    const updateCount = () => {
      const count = inputs.filter((input) => input.checked).length
      els.startImport.textContent = `Import selected (${count})`
      els.startImport.disabled = count === 0
    }
    inputs.forEach((input) => input.addEventListener('change', updateCount))
    updateCount()

    els.startImport.addEventListener('click', () => {
      const selectedIndexes = inputs
        .filter((input) => input.checked)
        .map((input) => Number(input.dataset.mediaIndex))
      const selected = siteImportCore.selectedSiteImportMedia(media, selectedIndexes)
      if (!selected.length) return
      inputs.forEach((input) => {
        input.disabled = true
        if (!input.checked) setItem(Number(input.dataset.mediaIndex), 'skipped', 'Skipped')
      })
      els.startImport.classList.add('hidden')
      resolve(selected)
    }, { once: true })
  })
}

async function importOne(job, item, onProgress = () => {}) {
  if (!/^https:\/\//i.test(item.url || '')) throw new Error('Missing original file URL.')
  const token = item.type === 'ugoira' ? '' : await downloadInExtension(item.url, onProgress)
  const upload = token ? { token } : await downloadOnBackend(job, item, onProgress)
  onProgress('Saving post…')
  const library = libraryPicker.library()
  const body = siteImportCore.siteImportPostBody(job, item, upload.token)
  if (library) body.library = library
  if (!libraryPicker.may('useAi')) body.autoTag = false

  const response = await NekoAuth.authFetch(`${instanceUrl}/api/posts`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(body),
  })
  const data = await response.json().catch(() => ({}))
  if (response.ok) return { id: data.id, duplicate: false, library }
  if (!rules.isDuplicatePost(response.status, data.detail)) {
    throw refusal(response, data.detail || `Post creation failed (HTTP ${response.status}).`)
  }
  return mergeDuplicate(job, data.detail, item)
}

// Danbooru's Cloudflare answers the backend's download 403 but lets this
// browser through (with its clearance cookie), so the extension fetches the
// original itself and uploads the bytes. Returns '' for any other host, or
// when the browser could not reach the file at all, to use the backend.
async function downloadInExtension(url, onProgress) {
  let host = ''
  try { host = new URL(url).hostname } catch {}
  if (!siteImportCore.isDanbooruHost(host) || typeof fetch !== 'function') return ''
  let response
  try {
    response = await fetch(url, { credentials: 'include', cache: 'no-store' })
  } catch {
    return ''
  }
  // Cloudflare can refuse the extension's request while still letting the
  // file open in a tab, so a 403 retries by loading it in one.
  if (response.status === 403 && chrome.tabs?.create && chrome.scripting?.executeScript) {
    onProgress('Opening the original in a background tab…')
    const blob = await downloadInTab(url)
    return uploadBlob(blob, url, onProgress)
  }
  // Same wording as the backend's /from-url, so the 429/503 back-off applies.
  if (!response.ok) throw new Error(`Failed to fetch URL: HTTP ${response.status}`)
  const started = Date.now()
  const total = Number(response.headers.get('content-length')) || 0
  const chunks = []
  let received = 0
  const reader = response.body?.getReader?.()
  if (reader) {
    for (;;) {
      const { done, value } = await reader.read()
      if (done) break
      chunks.push(value)
      received += value.byteLength
      onProgress(siteImportCore.downloadProgressText({ received, total }, Date.now() - started))
    }
  } else {
    chunks.push(await response.arrayBuffer())
  }
  const type = (response.headers.get('content-type') || '').split(';')[0].trim()
  return uploadBlob(new Blob(chunks, { type }), url, onProgress)
}

async function uploadBlob(blob, url, onProgress) {
  const formData = new FormData()
  formData.append('content', blob, new URL(url).pathname.split('/').pop() || 'original')
  onProgress('Uploading original…')
  const data = await api(`${instanceUrl}/api/uploads`, { method: 'POST', body: formData })
  if (!data.token) throw new Error('No upload token returned.')
  return data.token
}

const TAB_LOAD_TIMEOUT_MS = 60000

// Loads the file as a page in an inactive tab - the request a user's click
// makes - then reads it back from inside that tab, same-origin with the
// browser's own cookies, and closes the tab.
async function downloadInTab(url) {
  const tab = await chrome.tabs.create({ url, active: false })
  try {
    await waitForTabLoad(tab.id)
    const [injected] = await chrome.scripting.executeScript({
      target: { tabId: tab.id },
      func: readOwnDocumentAsDataUrl,
    })
    const result = injected?.result
    if (!result?.ok) throw new Error(`Failed to fetch URL: ${result?.error || 'the tab could not read the file'}`)
    return await (await fetch(result.dataUrl)).blob()
  } finally {
    chrome.tabs.remove(tab.id).catch(() => {})
  }
}

function waitForTabLoad(tabId) {
  return new Promise((resolve, reject) => {
    const timer = setTimeout(() => {
      chrome.tabs.onUpdated.removeListener(listener)
      reject(new Error('Failed to fetch URL: the original did not load in its tab'))
    }, TAB_LOAD_TIMEOUT_MS)
    function listener(id, info) {
      if (id !== tabId || info.status !== 'complete') return
      clearTimeout(timer)
      chrome.tabs.onUpdated.removeListener(listener)
      resolve()
    }
    chrome.tabs.onUpdated.addListener(listener)
    // It may have finished before the listener was in place.
    chrome.tabs.get(tabId).then((tab) => { if (tab?.status === 'complete') listener(tabId, tab) }, () => {})
  })
}

// Runs inside the tab. Serialized by executeScript: no outer references.
async function readOwnDocumentAsDataUrl() {
  try {
    const response = await fetch(location.href, { credentials: 'include' })
    if (!response.ok) return { ok: false, error: `HTTP ${response.status}` }
    const blob = await response.blob()
    const dataUrl = await new Promise((resolve, reject) => {
      const reader = new FileReader()
      reader.onload = () => resolve(reader.result)
      reader.onerror = () => reject(reader.error)
      reader.readAsDataURL(blob)
    })
    return { ok: true, dataUrl }
  } catch (error) {
    return { ok: false, error: error?.message || String(error) }
  }
}

async function downloadOnBackend(job, item, onProgress) {
  const uploadPath = item.type === 'ugoira' ? 'from-pixiv-ugoira' : 'from-url'
  const progressId = item.type === 'ugoira' ? '' : crypto.randomUUID()
  const uploadPayload = item.type === 'ugoira'
    ? { url: item.url, frames: item.frames }
    : { url: item.url, referer: item.referer || job.canonicalUrl, progressId }
  const stopFollowing = progressId ? followDownload(progressId, onProgress) : () => {}
  try {
    return await api(`${instanceUrl}/api/uploads/${uploadPath}`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(uploadPayload),
    })
  } finally {
    stopFollowing()
  }
}

// Poll the backend's byte count for a download once a second. Returns the
// function that stops polling.
function followDownload(progressId, onProgress) {
  const started = Date.now()
  let stopped = false
  let timer = null
  const tick = async () => {
    try {
      const response = await NekoAuth.authFetch(
        `${instanceUrl}/api/uploads/from-url/progress/${encodeURIComponent(progressId)}`,
        { cache: 'no-store' },
      )
      if (response.ok && !stopped) {
        onProgress(siteImportCore.downloadProgressText(await response.json(), Date.now() - started))
      }
    } catch {
      // Progress is a courtesy; the download itself carries on regardless.
    }
    if (!stopped) timer = setTimeout(tick, 1000)
  }
  timer = setTimeout(tick, 1000)
  return () => {
    stopped = true
    clearTimeout(timer)
  }
}

async function mergeDuplicate(job, detail, item) {
  const { postId, post: found, deleted } = rules.duplicateTarget(detail)
  const post = deleted
    ? await api(`${instanceUrl}/api/posts/${postId}/restore`, { method: 'POST' })
    : found
  if (!rules.mayMerge(post)) return { id: postId, duplicate: true, kept: true }
  await api(`${instanceUrl}/api/posts/${postId}`, {
    method: 'PUT',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(rules.mergePostBody(post, item)),
  })
  if (job.kind === 'pixiv' && libraryPicker.may('useAi')) {
    setStatus(`Post #${postId} already exists; running and saving its AI tags…`, 'working')
    await api(`${instanceUrl}/api/posts/${postId}/auto-tags/apply`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ profile: 'pixiv_import' }),
    })
  }
  return { id: postId, duplicate: true }
}

async function api(url, options) {
  const response = await NekoAuth.authFetch(url, options)
  const data = await response.json().catch(() => ({}))
  if (!response.ok) throw refusal(response, data.detail || `HTTP ${response.status}`)
  return data
}

// The error of a refused request, with what rules.throttleDelayMs goes by.
function refusal(response, detail) {
  const seconds = Number(response.headers.get('Retry-After') || detail?.retryAfter)
  return Object.assign(new Error(formatError(detail)), {
    detail, status: response.status, retryAfterMs: seconds > 0 ? seconds * 1000 : null,
  })
}

function formatError(detail) {
  if (typeof detail === 'string') return detail
  return globalThis.NekoBooruServerLibrary.refusalText(detail) || detail?.message || JSON.stringify(detail || 'Unknown error')
}

function renderItems(media, selectable = false) {
  els.items.innerHTML = ''
  media.forEach((item, index) => {
    const row = document.createElement('li')
    const mediaIndex = Number.isInteger(item.index) ? item.index : index
    const dimensions = item.width && item.height ? ` · ${item.width}×${item.height}` : ''
    const description = document.createElement('span')
    description.textContent = item.type === 'ugoira'
      ? `Animation${dimensions} · ${item.frameCount || item.frames?.length || 0} frames`
      : `${item.label || `Page ${mediaIndex + 1}`}${dimensions}`
    if (selectable) {
      const label = document.createElement('label')
      const input = document.createElement('input')
      input.type = 'checkbox'
      input.checked = true
      input.dataset.mediaIndex = String(mediaIndex)
      label.append(input, description)
      row.appendChild(label)
    } else {
      row.appendChild(description)
    }
    const state = document.createElement('strong')
    state.textContent = 'Waiting'
    row.appendChild(state)
    els.items.appendChild(row)
  })
}

function setItem(index, state, text) {
  const row = els.items.children[index]
  if (!row) return
  row.className = state
  row.querySelector('strong').textContent = text
}

function setStatus(message, kind) {
  els.status.textContent = message
  els.status.className = kind || ''
}
