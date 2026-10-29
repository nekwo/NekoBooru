// Downloads a booru original in the browser, for sites whose bot protection
// turns the backend's /from-url away (Danbooru's Cloudflare answers it 403)
// but lets the user's own browser through. The bytes are then uploaded to
// the backend like a dropped file.

const MIME_EXT = {
  'image/jpeg': 'jpg',
  'image/png': 'png',
  'image/gif': 'gif',
  'image/webp': 'webp',
  'video/mp4': 'mp4',
  'video/webm': 'webm',
}

function fileNameFor(url, type) {
  let name = ''
  try {
    name = decodeURIComponent(new URL(url).pathname.split('/').pop() || '')
  } catch {
    name = ''
  }
  if (/\.[a-z0-9]{2,5}$/i.test(name)) return name
  return `${name || 'original'}.${MIME_EXT[type] || 'bin'}`
}

/**
 * browserDownload(url, { signal, fetch, onProgress }) -> File
 * onProgress({ received, total }) after each chunk. Failures carry the same
 * "Failed to fetch URL: HTTP <status>" text as the backend's /from-url, so
 * the queue's 429/503 back-off treats both paths alike.
 */
export async function browserDownload(url, { signal, fetch: fetchImpl, onProgress, referrerPolicy = 'no-referrer' } = {}) {
  const doFetch = fetchImpl || globalThis.fetch
  let response
  try {
    response = await doFetch(url, { credentials: 'omit', referrerPolicy, signal })
  } catch (error) {
    if (error?.name === 'AbortError' || signal?.aborted) throw error
    throw new Error(`Failed to fetch URL: ${error?.message || error}`)
  }
  if (!response.ok) {
    const error = new Error(`Failed to fetch URL: HTTP ${response.status}`)
    error.upstreamStatus = response.status
    throw error
  }
  const type = (response.headers.get('content-type') || '').split(';')[0].trim()
  const total = Number(response.headers.get('content-length')) || null
  let blob
  if (response.body?.getReader && onProgress) {
    const reader = response.body.getReader()
    const chunks = []
    let received = 0
    for (;;) {
      const { done, value } = await reader.read()
      if (done) break
      chunks.push(value)
      received += value.byteLength
      onProgress({ received, total })
    }
    blob = new Blob(chunks, { type })
  } else {
    blob = await response.blob()
  }
  return new File([blob], fileNameFor(url, type), { type: type || blob.type })
}
