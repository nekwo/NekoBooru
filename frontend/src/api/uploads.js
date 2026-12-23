import { passes, sendInPieces } from './pieces.js'
import { API_BASE, ApiError, errorText, refused, request } from './request.js'
import { sendBytes } from './sendBytes.js'

// Up to here a file goes up in one request. As large as a piece is on the server.
const ONE_PIECE = 16 * 1024 * 1024

const finishPieces = (id) => request(`/uploads/pieces/${encodeURIComponent(id)}/finish`, { method: 'POST' })

const LOOK_AGAIN_MS = 1500
const MOST_TRIES = 8

const jobPath = (id) => `/upload-jobs/${encodeURIComponent(id)}`

// Has a job take a file that the server has already. Checking a large one can take
// longer than a proxy waits for the answer: the job says then how it went.
async function giveToJob(id, what, signal) {
  try {
    return await request(`${jobPath(id)}/content-from`, { method: 'POST', body: JSON.stringify(what) })
  } catch (error) {
    for (;;) {
      const now = await request(jobPath(id))
      if (now.status === 'content_ready') return now
      if (now.status === 'failed') throw new ApiError(errorText(now.error), { kind: 'http', detail: now.error })
      if (now.status !== 'uploading' || signal?.aborted) throw error
      await pause(LOOK_AGAIN_MS)
    }
  }
}

const pause = (ms) => new Promise((resolve) => setTimeout(resolve, ms))

// The job goes on without us: what is asked about it is asked again for some minutes.
async function askAgain(path) {
  for (let tries = 1; ; tries += 1) {
    try {
      return await request(path)
    } catch (error) {
      if (tries > MOST_TRIES || !passes(error)) throw error
      await pause(Math.min(30_000, 1000 * 2 ** tries))
    }
  }
}

async function savedByJob(id, onProgress) {
  for (;;) {
    await pause(LOOK_AGAIN_MS)
    const job = await askAgain(jobPath(id))
    if (job.status === 'completed') return { ...await askAgain(`/posts/${job.resultPostId}`), ...job.metrics }
    if (job.status !== 'publishing') {
      const detail = job.error || { message: job.message }
      if (detail.postId && !detail.deleted) detail.post = await askAgain(`/posts/${detail.postId}`)
      throw refused('/posts', { status: detail.code === 'duplicate_post' ? 409 : 400, detail, retryAfterMs: null })
    }
    onProgress?.(job.overallProgress)
  }
}

// Uploads, upload jobs, post creation and server-side URL fetches.
export const uploadsApi = {
  // Uploads
  // `how`: see sendInPieces().
  async uploadFile(file, how) {
    if (file.size > ONE_PIECE) return sendInPieces(file, finishPieces, how)
    const formData = new FormData()
    formData.append('content', file)
    return request('/uploads', {
      method: 'POST',
      body: formData,
    })
  },

  async uploadFromUrl(url) {
    return request('/uploads/from-url', {
      method: 'POST',
      body: JSON.stringify({ url }),
    })
  },

  async uploadFromYtdlp(url) {
    return request('/uploads/from-ytdlp', {
      method: 'POST',
      body: JSON.stringify({ url }),
    })
  },

  async uploadFromFediverse(url) {
    return request('/uploads/from-fediverse', {
      method: 'POST',
      body: JSON.stringify({ url }),
    })
  },

  async createUploadJob(data, idempotencyKey = null) {
    return request('/upload-jobs', {
      method: 'POST',
      headers: idempotencyKey ? { 'Idempotency-Key': idempotencyKey } : {},
      body: JSON.stringify(data),
    })
  },

  async getUploadJob(id) {
    return request(`/upload-jobs/${encodeURIComponent(id)}`)
  },

  // Gives a local job its file; `how` as for uploadFile().
  async uploadJobContent(id, file, how) {
    if (file.size <= ONE_PIECE) return sendBytes(`${jobPath(id)}/content`, file, how)
    return sendInPieces(file, (piecesId) => giveToJob(id, { piecesId }, how?.signal), how)
  },

  // The same with a file that was uploaded before: `token` is used up.
  async uploadJobContentFrom(id, token) {
    return giveToJob(id, { token })
  },

  async sampleUploadJob(id, data) {
    return request(`/upload-jobs/${encodeURIComponent(id)}/sample`, {
      method: 'POST',
      body: JSON.stringify(data),
    })
  },

  async renderUploadJob(id, data) {
    return request(`/upload-jobs/${encodeURIComponent(id)}/render`, {
      method: 'POST',
      body: JSON.stringify(data),
    })
  },

  async publishUploadJob(id, data, idempotencyKey = null) {
    return request(`/upload-jobs/${encodeURIComponent(id)}/publish`, {
      method: 'POST',
      headers: idempotencyKey ? { 'Idempotency-Key': idempotencyKey } : {},
      body: JSON.stringify(data),
    })
  },

  async cancelUploadJob(id) {
    return request(`/upload-jobs/${encodeURIComponent(id)}/cancel`, { method: 'POST' })
  },

  async retryUploadJob(id) {
    return request(`/upload-jobs/${encodeURIComponent(id)}/retry`, { method: 'POST' })
  },

  async deleteUploadJob(id) {
    const response = await fetch(`${API_BASE}/upload-jobs/${encodeURIComponent(id)}`, { method: 'DELETE' })
    if (!response.ok && response.status !== 404) throw new Error(`HTTP ${response.status}`)
    return null
  },

  async previewUploadAutoTags(token, data = {}) {
    return request(`/uploads/${encodeURIComponent(token)}/auto-tags/preview`, {
      method: 'POST',
      body: JSON.stringify(data),
    })
  },

  // Resolves to the post. A large file is saved by a job, however long that takes;
  // onProgress(percent) follows it. What it is refused with is the same either way.
  async createPost(data, onProgress) {
    const answer = await request('/posts', { method: 'POST', body: JSON.stringify({ ...data, mayAnswerLater: true }) })
    return answer.job ? savedByJob(answer.job.id, onProgress) : answer
  },

  // The original of a post on a saved booru, fetched by our server: { token }.
  async fetchFromBooru(booruId, postId) { return request('/uploads/from-booru', { method: 'POST', body: JSON.stringify({ booruId, postId }) }) },
  async fetchFromUrl({ url, referer, progressId }) { return request('/uploads/from-url', { method: 'POST', body: JSON.stringify({ url, referer, progressId }) }) },
  async getFromUrlProgress(progressId) { return request(`/uploads/from-url/progress/${encodeURIComponent(progressId)}`) },
}
