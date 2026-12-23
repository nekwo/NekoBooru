import { request } from './request.js'

const send = (method, body) => ({ method, body: JSON.stringify(body) })

// The CDN pictures can be sent through, for admins. Only the settings page asks
// for this, so it is not part of `api`.
export const imageCdnApi = {
  // { enabled, address, linkHours, cloudflareZone, cloudflareTokenSet }: the token itself never comes back.
  async get() { return request('/admin/image-cdn') },
  // The same with `cloudflareToken`; left out, the one that is kept stays; without a zone it is forgotten.
  async save(settings) { return request('/admin/image-cdn', send('PUT', settings)) },
  // { ok, message }
  async test() { return request('/admin/image-cdn/test', { method: 'POST' }) },
  // Ends every link given out so far.
  async newKey() { return request('/admin/image-cdn/new-key', { method: 'POST' }) },
}
