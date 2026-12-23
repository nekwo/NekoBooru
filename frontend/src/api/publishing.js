import { request } from './request.js'

// Publishing a library as a booru anyone can look at. Only the settings page asks
// for this, so it is not part of `api`.
const forLibrary = (library, rest = {}) => `?${new URLSearchParams({ library, ...rest })}`
const send = (method, body) => ({ method, body: JSON.stringify(body) })

export const publishingApi = {
  // For admins: { enabled }, whether anybody here may publish.
  async getSwitch() { return request('/admin/publishing') },
  async setSwitch(enabled) { return request('/admin/publishing', send('PUT', { enabled })) },

  // For admins: { enabled }, whether accounts may invite people on other servers to a whole library.
  async getInvitesSwitch() { return request('/admin/invites') },
  async setInvitesSwitch(enabled) { return request('/admin/invites', send('PUT', { enabled })) },
  // [{ id, label, createdAt, expiresAt, redeemedAt, lastUsedAt }]; a new one also has its `link`, told once.
  async getInvites(library) { return request(`/publishing/invites${forLibrary(library)}`) },
  async makeInvite(library, { label, days }) { return request(`/publishing/invites${forLibrary(library)}`, send('POST', { label, days })) },
  async takeBackInvite(id) { return request(`/publishing/invites/${id}`, { method: 'DELETE' }) },

  // `library`: 'mine', or for admins 'server'. null when there is no booru yet.
  async getBooru(library) { return request(`/publishing/booru${forLibrary(library)}`) },
  async saveBooru(library, booru) { return request(`/publishing/booru${forLibrary(library)}`, send('PUT', booru)) },
  async deleteBooru(library) { return request(`/publishing/booru${forLibrary(library)}`, { method: 'DELETE' }) },
  // What visitors would see of a booru that need not be saved: { posts, total, page, pages }.
  async previewBooru(library, booru, page) { return request(`/publishing/booru/preview${forLibrary(library, { page })}`, send('POST', booru)) },
}
