import {
  booruSearchTag,
  CATEGORIES,
  effectiveLimit,
  makeKey,
  mediaTypeFromExt,
  normalizeTagName,
  RemoteSearchError,
  SAFETY_ORDER,
  siteById,
} from '../sites'
import { parseQuery } from '../spelling'

// The adapter of a NekoBooru the account saved. All of them answer alike, through
// our own server (GET /api/boorus/{id}/posts), in the shape a public booru gives its
// visitors, and they understand a search exactly as this library does.
const LAST_PAGE = 1000
// Only in one's own library: a visitor's search with these is refused.
const NOT_FOR_VISITORS = new Set(['fav', 'favorite', 'pool'])

const text = (value) => (typeof value === 'string' ? value.trim() : '')
const positive = (value) => (Number(value) > 0 && Number.isFinite(Number(value)) ? Number(value) : null)

// Whatever another server says is checked here once more: it ends up in the library.
export function normalizeSavedPost(site, row) {
  const id = positive(row?.id)
  if (!Number.isSafeInteger(id)) return null
  const tags = []
  const tagCategories = {}
  const tagDisplayNames = {}
  for (const tag of Array.isArray(row.tags) ? row.tags : []) {
    const name = normalizeTagName(tag?.name)
    if (!name || Object.hasOwn(tagCategories, name)) continue
    tags.push(name)
    tagCategories[name] = CATEGORIES.has(tag.category) ? tag.category : 'general'
    if (booruSearchTag(name, tag.displayName) !== name) tagDisplayNames[name] = text(tag.displayName)
  }
  const { saved } = siteById(site) || {}
  const postUrl = saved?.private === false ? `${saved.address}?post=${id}` : null
  const source = /^https?:\/\//i.test(text(row.source)) ? text(row.source) : null
  const fileExt = text(row.extension).replace(/^\./, '').toLowerCase()
  const hash = (value, digits) => (new RegExp(`^[0-9a-f]{${digits}}$`).test(value) ? value : null)
  return {
    key: makeKey(site, id),
    site,
    id: String(id),
    postUrl,
    importSource: source || postUrl,
    thumbUrl: text(row.thumbUrl) || null,
    sampleUrl: null,
    fileUrl: text(row.fileUrl) || null,
    width: positive(row.width),
    height: positive(row.height),
    fileExt,
    mediaType: mediaTypeFromExt(fileExt),
    fileSize: positive(row.fileSize),
    safety: SAFETY_ORDER.includes(row.rating) ? row.rating : 'unsafe',
    rawRating: text(row.rating),
    tags,
    tagCategories,
    tagDisplayNames,
    source,
    md5: hash(row.md5, 32),
    sha256: hash(row.sha256, 64),
    score: null,
    createdAt: text(row.createdAt) || null,
    unavailable: text(row.fileUrl) ? null : 'no-file',
    referer: '',
  }
}

// The search without what only works at home, and with the unticked ratings left out: in
// its text, which a server of any version understands. An OR at the end would join them.
export function translateForSaved(query, { safety = {} } = {}) {
  const tokens = parseQuery(query)
  const kept = []
  const ignored = []
  const groupsDone = new Set()
  for (const token of tokens) {
    if (token.group && groupsDone.has(token.group)) continue
    // An OR with only some of its members would leave out what the others match.
    const together = token.group ? tokens.filter(({ group }) => group === token.group) : [token]
    groupsDone.add(token.group)
    if (together.some(({ key }) => NOT_FOR_VISITORS.has(key))) ignored.push(...together.map(({ raw }) => raw))
    else kept.push(together.map(({ raw }) => raw).join(' OR '))
  }
  if (kept.at(-1)?.toUpperCase() === 'OR') kept.pop()
  const hidden = SAFETY_ORDER.filter((level) => safety[level] === false).map((level) => `-safety:${level}`)
  return { q: [...kept, ...hidden].join(' '), ignored, note: null, nothingLeft: Boolean(ignored.length && !kept.length) }
}

// Our server's refusals (section "Saved boorus" of docs/hosting-program-plan.md) as
// what the section header understands.
function savedBooruError(site, error) {
  if (error?.name === 'AbortError' || error instanceof RemoteSearchError) return error
  const { status = null, retryAfterMs = null } = error
  const code = error?.detail?.code
  const fail = (kind, message = error?.message) => new RemoteSearchError({ site, status, retryAfterMs, kind, message })
  if (code === 'booru_gone') return fail('query', 'This booru is not there any more, or not open to you.')
  if (code === 'booru_moved') return fail('query')
  if (code === 'post_gone') return fail('unavailable')
  if (code === 'booru_unreachable') return fail('network')
  if (code === 'booru_busy' || status === 429 || status === 503) return fail('throttled')
  if (code === 'booru_search_disabled') return fail('disabled')
  return fail(status === 400 || status === 422 ? 'query' : 'upstream')
}

export function createSavedBooruAdapter(site) {
  const booruId = () => siteById(site).saved.id
  return Object.freeze({
    id: site,
    // Tags are spelled as in this library; nothing to look up first.
    sharesSpelling: true,
    pageCap: () => LAST_PAGE,
    pageCursor: (page) => ({ page }),
    translate: translateForSaved,
    normalize: (row) => normalizeSavedPost(site, row),

    async search({ query = '', options = {}, cursor = null, signal, api, limit } = {}) {
      const { q, ignored, note } = translateForSaved(query, options)
      const page = cursor?.page || 1
      const perPage = effectiveLimit(site, limit)
      let answer
      try {
        answer = await api.searchSavedBooru(booruId(), {
          q, page, limit: perPage, sort: options.sort || 'date', order: options.order || 'desc',
        }, signal)
      } catch (error) {
        throw savedBooruError(site, error)
      }
      const rows = Array.isArray(answer?.posts) ? answer.posts : []
      return {
        posts: rows.map((row) => normalizeSavedPost(site, row)).filter(Boolean),
        nextCursor: page < Math.min(Number(answer?.pages) || 0, LAST_PAGE) ? { page: page + 1 } : null,
        total: Number(answer?.total) >= 0 ? Number(answer.total) : null,
        totalIsEstimate: false,
        ignoredTerms: ignored,
        note,
      }
    },

    async getPost(postId, { signal, api } = {}) {
      let row
      try {
        row = await api.getSavedBooruPost(booruId(), postId, signal)
      } catch (error) {
        throw savedBooruError(site, error)
      }
      const post = normalizeSavedPost(site, row)
      if (!post) throw new RemoteSearchError({ site, kind: 'unavailable', message: 'The answer could not be read.' })
      return post
    },

    // Its links are our own server's and do not run out.
    refresh: async (post) => post,

    // Our server fetches the original itself: it knows the booru, and the key of a private one.
    fetchToServer: (post, { api }) => api.fetchFromBooru(booruId(), Number(post.id)),
  })
}
