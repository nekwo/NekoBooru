import { request } from './request.js'

// The library everyone on this server sees: the admin's choice of it, and moving
// one's own posts there.
export const serverLibraryApi = {
  // { name, everyoneShares, removeMetadata }; name is null for none.
  async getServerLibrary() { return request('/admin/server-library') },
  async updateServerLibrary(choice) { return request('/admin/server-library', { method: 'PUT', body: JSON.stringify(choice) }) },
  // { posts }: how many would become visible to everyone.
  async previewServerLibrary(name) { return request(`/admin/server-library/preview?${new URLSearchParams({ name })}`) },
  // { moved, skipped: [{ postId, reason }] }
  async movePostsToServerLibrary(postIds) { return request('/posts/to-server-library', { method: 'POST', body: JSON.stringify({ postIds }) }) },
}
