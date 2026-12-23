import { sendInPieces } from './pieces.js'
import { API_BASE, request } from './request.js'
import { sendBytes } from './sendBytes.js'

// Up to here a file goes up in one request. As large as a piece is on the server.
const ONE_PIECE = 16 * 1024 * 1024

const finishPieces = (id) => request(`/uploads/pieces/${encodeURIComponent(id)}/finish`, { method: 'POST' })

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
    const job = `/upload-jobs/${encodeURIComponent(id)}`
    if (file.size <= ONE_PIECE) return sendBytes(`${job}/content`, file, how)
    return sendInPieces(file, async (piecesId) => {
      try {
        return await request(`${job}/content-from`, { method: 'POST', body: JSON.stringify({ piecesId }) })
      } catch (error) {
        if (error.detail?.code !== 'upload_not_found') throw error
        // The job may have it already, and only the answer got lost.
        const now = await request(job)
        if (now.status !== 'content_ready') throw error
        return now
      }
    }, how)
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

  async createPost(data) {
    return request('/posts', {
      method: 'POST',
      body: JSON.stringify(data),
    })
  },

  // The original of a post on a saved booru, fetched by our server: { token }.
  async fetchFromBooru(booruId, postId) { return request('/uploads/from-booru', { method: 'POST', body: JSON.stringify({ booruId, postId }) }) },
  async fetchFromUrl({ url, referer, progressId }) { return request('/uploads/from-url', { method: 'POST', body: JSON.stringify({ url, referer, progressId }) }) },
  async getFromUrlProgress(progressId) { return request(`/uploads/from-url/progress/${encodeURIComponent(progressId)}`) },
}
