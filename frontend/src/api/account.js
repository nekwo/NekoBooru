import { API_BASE, request } from './request.js'

// One's own account: its space, taking the library along, leaving.
export const accountApi = {
  // { used, limit, deleted } in bytes; limit is null for none. `deleted`: the part of `used` that deleted posts take.
  async getStorage() { return request('/account/storage') },
  // What was uploaded, is no post and is not being worked on: { count, bytes }.
  async getLeftOverUploads() { return request('/uploads/left-over') },
  // Answers with what is left of it.
  async deleteLeftOverUploads() { return request('/uploads/left-over', { method: 'DELETE' }) },
  // At once and for good: { removed, bytes }.
  async removeDeletedPosts() { return request('/account/deleted-posts/remove', { method: 'POST' }) },
  // A ZIP the browser saves as it comes, so it is a link and not a request.
  exportLibraryUrl: `${API_BASE}/account/export`,
  async deleteAccount(password) { return request('/account/delete', { method: 'POST', body: JSON.stringify({ password }) }) },
}
