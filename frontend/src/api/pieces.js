// Large files go up in pieces: a broken connection costs one piece at most, and an
// upload that was cut off goes on when the same file is chosen again.
import { request } from './request.js'
import { sendBytes } from './sendBytes.js'

// Tries in a row that bring nothing more, before it is left to the person: about two minutes.
const MOST_TRIES = 8
const LONGEST_PAUSE_MS = 30_000

const pieces = (id) => `/uploads/pieces/${encodeURIComponent(id)}`

/**
 * Sends `file` and resolves to what `finish(id)` answers, which is asked once all of it is there.
 *   onProgress(sent, total)
 *   onWaiting(true | false)   the server cannot be reached and is asked again in a while; or it answers again
 *   signal                    gives the upload up, here and on the server. Without it the upload can be gone on with.
 */
export async function sendInPieces(file, finish, { onProgress, onWaiting, signal } = {}) {
  let id = null
  let received = 0
  let tries = 0

  function arrived(bytes) {
    if (bytes > received) tries = 0
    received = bytes
    onProgress?.(received, file.size)
  }

  async function patiently(what) {
    for (;;) {
      try {
        const answer = await what()
        onWaiting?.(false)
        return answer
      } catch (error) {
        if (signal?.aborted || !passes(error)) throw error
        // Time without any connection does not count.
        if (navigator.onLine !== false) tries += 1
        if (tries > MOST_TRIES) throw error
        onWaiting?.(true)
        await pause(error.retryAfterMs ?? Math.min(LONGEST_PAUSE_MS, 1000 * 2 ** tries), signal)
      }
    }
  }

  async function start() {
    const known = rememberedId(file)
    if (known) {
      try {
        return await request(pieces(known), { signal })
      } catch (error) {
        if (error.status !== 404) throw error
        forget(file)
      }
    }
    return request('/uploads/pieces', { method: 'POST', body: JSON.stringify({ name: file.name, size: file.size }), signal })
  }

  try {
    const upload = await patiently(start)
    id = upload.id
    remember(file, id)
    arrived(upload.received)

    // After a try that broke off, only the server knows how much of it arrived.
    let sure = true
    while (received < file.size) {
      await patiently(async () => {
        if (!sure) arrived((await request(pieces(id), { signal })).received)
        sure = false
        if (received < file.size) await sendNext(upload.pieceSize)
        sure = true
      })
    }
    const answer = await patiently(() => finish(id))
    forget(file)
    return answer
  } catch (error) {
    if (signal?.aborted) {
      forget(file)
      if (id) request(pieces(id), { method: 'DELETE' }).catch(() => {}) // The server forgets it after a day anyway.
    } else if (error.detail?.code === 'upload_not_found') {
      forget(file)
    }
    throw error
  }

  async function sendNext(most) {
    const from = received
    try {
      const answer = await sendBytes(`${pieces(id)}?offset=${from}`, file.slice(from, from + most), {
        onProgress: (sent) => onProgress?.(from + sent, file.size),
        signal,
      })
      arrived(answer.received)
    } catch (error) {
      if (error.detail?.code !== 'wrong_offset') throw error
      arrived(error.detail.received)
    }
  }
}

// Whether the same request may well work in a while. A 429 without a time is about too many unfinished uploads.
// Above 519 a CDN speaks for a server that it did not reach, or did not wait for.
export const passes = ({ kind, status, retryAfterMs }) => kind === 'network' || [408, 502, 503, 504].includes(status) || status > 519
  || (status === 429 && retryAfterMs !== null)

function pause(ms, signal) {
  return new Promise((resolve) => {
    const end = () => {
      clearTimeout(timer)
      window.removeEventListener('online', end)
      signal?.removeEventListener('abort', end)
      resolve()
    }
    const timer = setTimeout(end, ms)
    window.addEventListener('online', end)
    signal?.addEventListener('abort', end)
  })
}

// Uploads under way, by file, so that they are found again after a reload.
const STORAGE_KEY = 'nekobooru.uploadsUnderWay'
const KEEP_MS = 24 * 60 * 60 * 1000 // as long as the server does

const nameOf = (file) => `${file.name}|${file.size}|${file.lastModified}`

function underWay() {
  try {
    const kept = Object.entries(JSON.parse(localStorage.getItem(STORAGE_KEY)) || {})
    return Object.fromEntries(kept.filter(([, { at }]) => Date.now() - at < KEEP_MS))
  } catch {
    return {}
  }
}

const rememberedId = (file) => underWay()[nameOf(file)]?.id

function remember(file, id) {
  save({ ...underWay(), [nameOf(file)]: { id, at: Date.now() } })
}

function forget(file) {
  const kept = underWay()
  delete kept[nameOf(file)]
  save(kept)
}

function save(kept) {
  try {
    localStorage.setItem(STORAGE_KEY, JSON.stringify(kept))
  } catch { /* Then a reload starts the upload again. */ }
}
