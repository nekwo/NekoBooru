// The results a visitor steps through from post to post: the grid's page and
// the pages around it, loaded as the visitor gets near them. The grid itself
// keeps showing its own page.
import api from '../api'

// With fewer posts than this left to step to, the next page is asked for.
const ASK_AHEAD = 15
// The pages farthest behind are let go while at least this many posts stay.
const KEPT_POSTS = 600

// `search` is the grid's { query, page, limit, sort, order }; without it the
// list ends where the grid does. `total` and `pages` are the server's counts.
export function createResultWalk(ids = [], { search = null, total = 0, pages = 0 } = {}) {
  const loaded = [{ page: search?.page ?? 1, ids, total, pages }]
  let list = ids
  let listed = new Set(ids)
  // Directions (1 is forward, -1 back) with a request on its way, or no use in another.
  const closed = new Set()

  const edgeOf = (step) => (step > 0 ? loaded.at(-1) : loaded[0])

  // The posts of the next page that way, once they are in the list; null when
  // there are enough already or none to be had.
  async function loadAhead(id, step) {
    const index = list.indexOf(id)
    const left = step > 0 ? list.length - 1 - index : index
    const edge = edgeOf(step)
    const page = edge.page + step
    if (index < 0 || left >= ASK_AHEAD || page < 1 || page > edge.pages || closed.has(step)) return null
    closed.add(step)
    const { query, ...rest } = search
    const answer = await api.getPosts({ q: query, ...rest, page }).catch(() => null)
    const posts = answer?.results || []
    const added = posts.filter((post) => !listed.has(post.id)).map((post) => post.id)
    // Another total: posts moved from page to page. Unless this one overlaps
    // the list, some may be missing in between, and the server is asked instead.
    if (!posts.length || (answer.total !== edge.total && added.length === posts.length)) return null
    closed.delete(step)
    if (edge !== edgeOf(step)) return null // Let go meanwhile.
    const next = { page, ids: added, total: answer.total, pages: answer.pages }
    if (step > 0) loaded.push(next)
    else loaded.unshift(next)
    letGo(-step)
    list = loaded.flatMap((part) => part.ids)
    listed = new Set(list)
    return posts
  }

  function letGo(side) {
    let count = loaded.reduce((sum, part) => sum + part.ids.length, 0)
    while (count - edgeOf(side).ids.length >= KEPT_POSTS) {
      count -= edgeOf(side).ids.length
      if (side > 0) loaded.pop()
      else loaded.shift()
      closed.delete(side)
    }
  }

  return {
    ids: () => list,
    has: (id) => listed.has(id),
    loadAhead,
  }
}
