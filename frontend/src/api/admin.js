import { API_BASE, request } from './request.js'

const send = (method, body) => ({ method, body: JSON.stringify(body) })

// What only an admin may ask of the server and its accounts.
export const adminApi = {
  // The account and everything only it owns.
  async deleteUser(id) { return request(`/admin/users/${id}`, { method: 'DELETE' }) },

  // What admins did, newest first; `before` is the id of the last one known.
  async getAdminLog(before) { return request(`/admin/log${before ? `?before=${before}` : ''}`) },

  // What waits for an admin: how many open reports, and the room on the disk.
  async getAdminNotices() { return request('/admin/notices') },

  // What accounts reported. The file is there for as long as the report is open.
  async getReports() { return request('/admin/reports') },
  reportFileUrl(id) { return `${API_BASE}/admin/reports/${id}/file` },
  async dismissReport(id) { return request(`/admin/reports/${id}/dismiss`, { method: 'POST' }) },
  // `block`: nobody can add the file again. `everywhere`: also out of every other library.
  async removeReportedPost(postId, { block, everywhere }) {
    return request(`/admin/posts/${postId}/remove`, send('POST', { block, everywhere }))
  },

  // Files nobody may add here.
  async getBlockedFiles() { return request('/admin/blocked-files') },
  async unblockFile(sha256) { return request(`/admin/blocked-files/${encodeURIComponent(sha256)}`, { method: 'DELETE' }) },

  // Who can make an account themselves, and the codes for it. A code is told once, when it is made.
  async getSignUp() { return request('/admin/sign-up') },
  async updateSignUp(mode) { return request('/admin/sign-up', send('PUT', { mode })) },
  async getSignUpCodes() { return request('/admin/sign-up-codes') },
  async createSignUpCode(code) { return request('/admin/sign-up-codes', send('POST', code)) },
  async deleteSignUpCode(id) { return request(`/admin/sign-up-codes/${id}`, { method: 'DELETE' }) },

  async getAdminTerms() { return request('/admin/terms') },
  async updateAdminTerms(terms) { return request('/admin/terms', send('PUT', terms)) },
}
