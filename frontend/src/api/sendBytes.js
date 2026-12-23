// request() for a body whose progress is told: fetch() cannot do that.
import { API_BASE, ApiError, BACKEND_LABEL, refused, secondsToMs } from './request.js'

/**
 * PUTs `body` and resolves to the answer; throws ApiError as request() does.
 *   onProgress(sent, total)
 *   signal   gives it up
 */
export function sendBytes(endpoint, body, { onProgress, signal } = {}) {
  return new Promise((resolve, reject) => {
    if (signal?.aborted) return reject(givenUp())
    const xhr = new XMLHttpRequest()
    const giveUp = () => xhr.abort()
    signal?.addEventListener('abort', giveUp)
    xhr.open('PUT', `${API_BASE}${endpoint}`)
    xhr.setRequestHeader('Content-Type', body.type || 'application/octet-stream')
    xhr.upload.onprogress = (event) => {
      if (event.lengthComputable) onProgress?.(event.loaded, event.total)
    }
    xhr.onerror = () => reject(new ApiError(`Backend server is not running. Please start ${BACKEND_LABEL}.`, { kind: 'network' }))
    xhr.onabort = () => reject(givenUp())
    xhr.onload = () => {
      let answer = null
      try { answer = JSON.parse(xhr.responseText || '{}') } catch { /* A proxy's page, say. */ }
      if (xhr.status >= 200 && xhr.status < 300) return resolve(answer)
      reject(refused(endpoint, {
        status: xhr.status, detail: answer?.detail ?? null, retryAfterMs: secondsToMs(xhr.getResponseHeader('Retry-After')),
      }))
    }
    xhr.onloadend = () => signal?.removeEventListener('abort', giveUp)
    xhr.send(body)
  })
}

const givenUp = () => new ApiError('The upload was cancelled.', { kind: 'aborted' })
