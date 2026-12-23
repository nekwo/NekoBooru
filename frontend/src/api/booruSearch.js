import { request } from './request.js'

// Booru search relays and lookups (docs/booru-search-plan.md section 2).
export const booruSearchApi = {
  // Booru search (docs/booru-search-plan.md section 2)
  async getBooruSearchStatus() { return request('/booru-search/status') },
  async searchGelbooru(params, signal) { return request(`/booru-search/gelbooru?${new URLSearchParams(params)}`, { signal }) },
  async searchSafebooru(params, signal) { return request(`/booru-search/safebooru?${new URLSearchParams(params)}`, { signal }) },
  // hashes: key -> the booru's SHA-256 or MD5 of its original, so a copy that came from elsewhere is found too.
  // library: 'mine' or 'server', the one an import would go to; the answer's `shared` is seen from there.
  async lookupInLibrary(keys, hashes = {}, library) {
    const ofLength = (digits) => Object.fromEntries(Object.entries(hashes).filter(([, hash]) => hash.length === digits))
    return request('/booru-search/in-library', { method: 'POST', body: JSON.stringify({ keys, md5s: ofLength(32), sha256s: ofLength(64), library }) })
  },
  // The NekoBoorus this account saved: { boorus }. Their posts come through our own server; `id` is the saved booru's.
  async getSavedBoorus() { return request('/boorus') },
  async searchSavedBooru(id, params, signal) { return request(`/boorus/${id}/posts?${new URLSearchParams(params)}`, { signal }) },
  async getSavedBooruPost(id, postId, signal) { return request(`/boorus/${id}/posts/${encodeURIComponent(postId)}`, { signal }) },
  async gelbooruTagCategories(tags) { return request('/booru-search/gelbooru-categories', { method: 'POST', body: JSON.stringify({ tags }) }) },
  // The plan calls this both as (tags, tagCategories) and as ({ tags, tagCategories }); accept either.
  async danbooruNames(tags, tagCategories) {
    const body = Array.isArray(tags) ? { tags, tagCategories } : { tags: tags?.tags, tagCategories: tags?.tagCategories }
    return request('/site-imports/danbooru-names', { method: 'POST', body: JSON.stringify(body) })
  },
}
