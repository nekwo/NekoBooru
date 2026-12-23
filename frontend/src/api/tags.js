import { request } from './request.js'

// `library` names whose tags a call is about: 'mine' (or nothing), or for an admin
// 'server'. The lists take it with their other parameters.
function forLibrary(library, rest = {}) {
  const query = new URLSearchParams({ ...(library && { library }), ...rest }).toString()
  return query && `?${query}`
}

function autocompleteParams(q, { nameParts, library } = {}) {
  const params = new URLSearchParams({ q })
  if (nameParts) params.set('nameParts', 'true')
  // Only tags of one library: 'mine', 'server' or 'user:<name>'.
  if (library) params.set('library', library)
  return params
}

// Tags, implications and aliases.
export const tagsApi = {
  // Tags
  async getTags(params = {}) {
    const query = new URLSearchParams(params).toString()
    return request(`/tags${query ? `?${query}` : ''}`)
  },

  async autocomplete(q, options) {
    return request(`/tags/autocomplete?${autocompleteParams(q, options)}`)
  },

  // { tags, unanswered }: also tags this library does not have yet, from public
  // boorus, and the names of the boorus that did not answer. The server asks
  // none unless booru suggestions are enabled in settings.
  async autocompleteWithBoorus(q, options = {}) {
    const params = autocompleteParams(q, options)
    params.set('includeRemote', 'true')
    // Ask the boorus even with that setting off, for a field whose purpose is
    // finding the booru's name for a tag.
    if (options.forceRemote) params.set('forceRemote', 'true')
    return request(`/tags/autocomplete?${params}`)
  },

  async getTag(name) {
    return request(`/tags/${encodeURIComponent(name)}`)
  },

  async createTag(data, library) {
    return request(`/tags${forLibrary(library)}`, {
      method: 'POST',
      body: JSON.stringify(data),
    })
  },

  async updateTag(name, data, library) {
    return request(`/tags/${encodeURIComponent(name)}${forLibrary(library)}`, {
      method: 'PUT',
      body: JSON.stringify(data),
    })
  },

  // Sankaku's name for a tag, looked up on the backend the first time it is needed.
  async resolveSankakuName(name) {
    return request(`/tags/${encodeURIComponent(name)}/sankaku-name`, { method: 'POST' })
  },

  // e621's name for a tag (yui_hirasawa for hirasawa_yui), same contract.
  async resolveE621Name(name) {
    return request(`/tags/${encodeURIComponent(name)}/e621-name`, { method: 'POST' })
  },

  // Refused with 409 closes_booru, until closeBooru, when a public booru would show nothing without the tag,
  // and with shows_posts, until showPosts, when it would show the posts with it.
  async deleteTag(name, library, sure = {}) {
    return request(`/tags/${encodeURIComponent(name)}${forLibrary(library, sure)}`, { method: 'DELETE' })
  },

  async getCategories(library) {
    return request(`/tag-categories${forLibrary(library)}`)
  },

  // Implications
  async getImplications(params = {}) {
    const query = new URLSearchParams(params).toString()
    return request(`/tag-implications${query ? `?${query}` : ''}`)
  },

  async createImplication(data, library) {
    return request(`/tag-implications${forLibrary(library)}`, {
      method: 'POST',
      body: JSON.stringify(data),
    })
  },

  async deleteImplication(id, library) {
    return request(`/tag-implications/${id}${forLibrary(library)}`, { method: 'DELETE' })
  },

  // Aliases
  async getAliases(params = {}) {
    const query = new URLSearchParams(params).toString()
    return request(`/tag-aliases${query ? `?${query}` : ''}`)
  },

  async createAlias(data, library) {
    return request(`/tag-aliases${forLibrary(library)}`, {
      method: 'POST',
      body: JSON.stringify(data),
    })
  },

  // Refused as deleteTag() is, when the alias tells such a booru which posts to leave out.
  async deleteAlias(id, library, sure = {}) {
    return request(`/tag-aliases/${id}${forLibrary(library, sure)}`, { method: 'DELETE' })
  },

  // What Danbooru's current aliases would merge, rename or add here; changes nothing.
  async previewDanbooruAliasSync(library) {
    return request(`/tag-aliases/danbooru-sync/preview${forLibrary(library)}`, { method: 'POST' })
  },

  // Apply the [{ alias, target }] pairs kept from a preview.
  async applyDanbooruAliasSync(pairs, library) {
    return request(`/tag-aliases/danbooru-sync/apply${forLibrary(library)}`, {
      method: 'POST',
      body: JSON.stringify({ pairs }),
    })
  },
}
