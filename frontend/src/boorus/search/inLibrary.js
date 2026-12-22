import { reactive } from 'vue'
import { isRemoteKey } from '../sites'

// "Already in NekoBooru" lookup for remote posts (section 3.6.1 of
// docs/booru-search-plan.md). Keys from every page that arrives within a short
// window go out as one POST /api/booru-search/in-library request, so a search
// across five boorus costs one round trip instead of five. The badges it
// feeds are a courtesy: a failed request is retried once and then dropped.

export const COALESCE_MS = 150
export const CHUNK_SIZE = 200
export const RETRY_DELAY_MS = 2000

// `shared`: only a library somebody shares has it, not your own.
const entry = (postId, shared) => (shared === true ? { postId, shared } : { postId })

function chunked(list, size) {
  const chunks = []
  for (let i = 0; i < list.length; i += size) chunks.push(list.slice(i, i + size))
  return chunks
}

function sleep(ms) {
  return new Promise((resolve) => setTimeout(resolve, ms))
}

/**
 * createInLibraryLookup(api)
 *   -> { found, lookup(keys, md5s?): Promise<void>, lookupNow(key, md5?, library?): Promise<{postId, shared?}|null>, mark(key, postId, shared?), dispose() }
 *
 * `found` is a reactive Map<key, { postId, shared? }> holding only keys that are in
 * a library you may see. `lookup` skips keys already asked (or known), waits
 * COALESCE_MS for more, then posts chunks of CHUNK_SIZE; its promise settles
 * when that batch is done and never rejects. `lookupNow` is for the import
 * queue: one key, no coalescing, no cache of a negative answer, errors thrown;
 * `library` is the one the import goes to, and `shared` then means it has none.
 * `md5s` (key -> MD5 of the booru's original) lets the server also match a
 * copy of the same file imported from another booru.
 */
export function createInLibraryLookup(api, { delayMs = COALESCE_MS, chunkSize = CHUNK_SIZE, retryDelayMs = RETRY_DELAY_MS } = {}) {
  const found = reactive(new Map())
  const asked = new Set()
  const md5ByKey = new Map()
  let pending = new Set()
  let waiters = []
  let timer = null
  let disposed = false

  function record(answer) {
    for (const [key, value] of Object.entries(answer || {})) {
      const postId = Number(value?.postId)
      if (isRemoteKey(key) && Number.isSafeInteger(postId) && postId > 0) found.set(key, entry(postId, value.shared))
    }
  }

  function md5sFor(keys) {
    const md5s = {}
    for (const key of keys) if (md5ByKey.has(key)) md5s[key] = md5ByKey.get(key)
    return md5s
  }

  function remember(key, md5) {
    if (typeof md5 === 'string' && /^[0-9a-f]{32}$/i.test(md5)) md5ByKey.set(key, md5.toLowerCase())
  }

  async function send(chunk) {
    for (let attempt = 0; attempt < 2; attempt += 1) {
      if (attempt) await sleep(retryDelayMs)
      if (disposed) return
      try {
        const data = await api.lookupInLibrary(chunk, md5sFor(chunk))
        if (!disposed) record(data?.found)
        return
      } catch {
        // Retried once below; after that the keys may be asked again later.
      }
    }
    for (const key of chunk) asked.delete(key)
  }

  async function flush() {
    timer = null
    const keys = [...pending]
    const settle = waiters
    pending = new Set()
    waiters = []
    await Promise.all(chunked(keys, chunkSize).map(send))
    for (const resolve of settle) resolve()
  }

  function lookup(keys, md5s = {}) {
    for (const key of keys || []) {
      if (!isRemoteKey(key) || asked.has(key) || found.has(key)) continue
      remember(key, md5s?.[key])
      asked.add(key)
      pending.add(key)
    }
    if (disposed || (!pending.size && !timer)) return Promise.resolve()
    return new Promise((resolve) => {
      waiters.push(resolve)
      if (!timer) timer = setTimeout(flush, delayMs)
    })
  }

  async function lookupNow(key, md5, library) {
    if (!isRemoteKey(key)) return null
    remember(key, md5)
    const data = await api.lookupInLibrary([key], md5sFor([key]), library)
    const value = data?.found?.[key]
    // Seen from the server library, `shared` says nothing about your own, which
    // is what the badges show.
    if (value && library === 'server') return entry(Number(value.postId), value.shared)
    asked.add(key)
    if (value) record({ [key]: value })
    else found.delete(key)
    return found.get(key) || null
  }

  function mark(key, postId, shared = false) {
    const id = Number(postId)
    if (!isRemoteKey(key) || !Number.isSafeInteger(id) || id <= 0) return
    asked.add(key)
    found.set(key, entry(id, shared))
  }

  function dispose() {
    disposed = true
    if (timer) clearTimeout(timer)
    timer = null
    pending = new Set()
    for (const resolve of waiters) resolve()
    waiters = []
  }

  return { found, lookup, lookupNow, mark, dispose }
}
