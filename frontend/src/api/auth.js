import { request } from './request.js'

// Sessions, users, shares and API tokens.
export const authApi = {
  // Auth
  async getAuthStatus() {
    return request('/auth/status')
  },

  // For anyone, signed in or not; `text` is null when there are none.
  async getTerms() {
    return request('/auth/terms')
  },

  async bootstrapAdmin(username, password, setupCode) {
    return request('/auth/bootstrap-admin', {
      method: 'POST',
      body: JSON.stringify({ username, password, setupCode }),
    })
  },

  async login(username, password) {
    return request('/auth/login', {
      method: 'POST',
      body: JSON.stringify({ username, password }),
    })
  },

  // Answers as login() does: whoever made the account is signed in.
  async signUp(username, password, code) {
    return request('/auth/sign-up', {
      method: 'POST',
      body: JSON.stringify({ username, password, code }),
    })
  },

  async logout() {
    return request('/auth/logout', { method: 'POST' })
  },

  async getMe() {
    return request('/auth/me')
  },

  // Signs the account out everywhere but here.
  async changePassword(current, next) {
    return request('/auth/password', {
      method: 'POST',
      body: JSON.stringify({ current, new: next }),
    })
  },

  async getUsers() {
    return request('/auth/users')
  },

  async getDirectory() {
    return request('/auth/directory')
  },

  async createUser(data) {
    return request('/auth/users', {
      method: 'POST',
      body: JSON.stringify(data),
    })
  },

  async updateUser(id, data) {
    return request(`/auth/users/${id}`, {
      method: 'PATCH',
      body: JSON.stringify(data),
    })
  },

  async getShares() { return request('/auth/shares') },
  async setShares(granteeUsernames) { return request('/auth/shares', { method: 'PUT', body: JSON.stringify({ granteeUsernames }) }) },
  // Not to see a library somebody shares with you, or to see it after all.
  async setShareDeclined(username, declined) { return request('/auth/shares/declined', { method: 'PUT', body: JSON.stringify({ username, declined }) }) },

  async getApiTokens() { return request('/auth/tokens') },
  async createApiToken(label) { return request('/auth/tokens', { method: 'POST', body: JSON.stringify({ label }) }) },
  async deleteApiToken(id) { return request(`/auth/tokens/${id}`, { method: 'DELETE' }) },
}
