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

  // For admins, this server's old address: { from, address }, both null when it never moved. Saying it tells the lists its
  // boorus are on, and the answer then has { told, notTold }, their addresses. `from`: null takes it back.
  async getMoved() { return request('/admin/moved') },
  async sayItMoved(from) { return request('/admin/moved', send('PUT', { from })) },

  // Asks the admin of another server to put this booru on their list.
  async applyToList({ server, note, library }) { return request('/publishing/applications', send('POST', { server, note, library })) },
  // For admins, this server's own list: { taking, address }, and who asked: [{ id, address, title, note, state, keyChanged, at, decidedBy,
  // problem, checkedAt, adult, titleBefore, adultAdded, saysNotAdult, movedFrom }], where `problem` is 'closed' or 'unreachable'
  // and keeps the booru from being shown. The last four are what changed there since an admin decided.
  async getListSwitch() { return request('/admin/directory') },
  async setListSwitch(taking) { return request('/admin/directory', send('PUT', { taking })) },
  async getListEntries() { return request('/admin/directory/entries') },
  // `adult`: puts the mark on or takes it off; left out, it stays.
  async decideOnEntry(id, state, adult) { return request(`/admin/directory/entries/${id}`, send('POST', { state, adult })) },

  // `library`: 'mine', or for admins 'server'. null when there is no booru yet.
  async getBooru(library) { return request(`/publishing/booru${forLibrary(library)}`) },
  async saveBooru(library, booru) { return request(`/publishing/booru${forLibrary(library)}`, send('PUT', booru)) },
  async deleteBooru(library) { return request(`/publishing/booru${forLibrary(library)}`, { method: 'DELETE' }) },
  // What visitors would see of a booru that need not be saved: { posts, total, page, pages }.
  async previewBooru(library, booru, page) { return request(`/publishing/booru/preview${forLibrary(library, { page })}`, send('POST', booru)) },
}
