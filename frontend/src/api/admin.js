import { request } from './request.js'

const send = (method, body) => ({ method, body: JSON.stringify(body) })

// What only an admin may ask of the server and its accounts.
export const adminApi = {
  // The account and everything only it owns.
  async deleteUser(id) { return request(`/admin/users/${id}`, { method: 'DELETE' }) },

  async getAdminTerms() { return request('/admin/terms') },
  async updateAdminTerms(terms) { return request('/admin/terms', send('PUT', terms)) },
}
