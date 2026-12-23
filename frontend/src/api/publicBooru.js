import { request } from './request.js'

// Published boorus, for anyone: asked as a stranger, without the sign-in cookie.
// Not part of `api`, so that only the page that shows them downloads it.
const ask = (path, options) => request(`/public/v1/boorus/${path}`, { ...options, credentials: 'omit' })

export const publicBooruApi = {
  // { name, title, description, contact, posts, adult, updatedAt }
  async getBooru(name) { return ask(encodeURIComponent(name)) },
  // { posts, total, page, pages }
  async getPosts(name, { q, page, limit }, options) {
    const query = new URLSearchParams({ page, limit })
    if (q) query.set('q', q)
    return ask(`${encodeURIComponent(name)}/posts?${query}`, options)
  },
  async getPost(name, id) { return ask(`${encodeURIComponent(name)}/posts/${encodeURIComponent(id)}`) },
  // { tags }: suggestions, each with how many of the published posts have the tag.
  async getTags(name, q) { return ask(`${encodeURIComponent(name)}/tags?${new URLSearchParams({ q })}`) },
}
