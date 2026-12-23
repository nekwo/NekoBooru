import { request } from './request.js'

// The boorus an account saves, finds and follows. Only the Boorus page asks for this,
// so it is not part of `api`; what every page needs of them is in booruSearch.js.
const send = (method, body) => ({ method, body: JSON.stringify(body) })

export const savedBoorusApi = {
  // What is at an address, a public booru's or an invite link: nothing is added by it.
  async preview(address) { return request('/boorus/preview', send('POST', { address })) },
  async add(address) { return request('/boorus', send('POST', { address })) },
  async setOrder(ids) { return request('/boorus/order', send('PUT', { ids })) },
  async remove(id) { return request(`/boorus/${id}`, { method: 'DELETE' }) },

  // { here: [{ address, title, note, adult }], listed: [the same], neighbours: [with `via` too] }; the addresses of
  // `here`, this server's own, are paths: /b/<name>
  async find() { return request('/boorus/find') },
  // { boorus: [{ address, everyone }] }: what this account hid, and for an admin what is hidden for everybody.
  async getHidden() { return request('/boorus/hidden') },
  // `everyone`: for admins, out of everybody's list here.
  async hide(address, everyone = false) { return request('/boorus/hidden', send('POST', { address, everyone })) },
  async unhide(address, everyone = false) { return request('/boorus/hidden', send('DELETE', { address, everyone })) },

  // Searches whose new posts are collected about once an hour: { follows: [{ id, booruId, q, newCount, checkedAt, problem }] }
  async getFollows() { return request('/boorus/follows') },
  async follow(booruId, q) { return request('/boorus/follows', send('POST', { booruId, q })) },
  async unfollow(id) { return request(`/boorus/follows/${id}`, { method: 'DELETE' }) },
  async getNew(page) { return request(`/boorus/new?${new URLSearchParams({ page })}`) },
  // `followId`: null for all of them.
  async markSeen(followId) { return request('/boorus/new/seen', send('POST', { followId })) },
}
