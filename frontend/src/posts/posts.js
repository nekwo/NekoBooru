import { defineStore } from 'pinia'
import { ref, toRaw } from 'vue'
import { normalizeLibrary } from './librarySearch.js'
import { createResultWalk } from './resultWalk.js'

// Beyond this the posts seen longest ago go first, except those of the grid and
// of the results being stepped through (at most 500 and 1100).
const MOST_KNOWN_POSTS = 2000

export const usePostsStore = defineStore('posts', () => {
  const query = ref('')
  // Whose posts are searched (see librarySearch.js); '' is everyone's.
  const library = ref('')

  // Effective browse context (the exact query/sort/order/library the grid last
  // fetched, unticked ratings included) so the post view can navigate prev/next
  // through the same filtered, sorted set the user is looking at.
  const browseContext = ref({ query: '', sort: 'date', order: 'desc', hide: '', library: '' })
  function setBrowseContext(ctx) {
    browseContext.value = {
      query: ctx.query || '',
      sort: ctx.sort || 'date',
      order: ctx.order || 'desc',
      hide: ctx.hide || '',
      library: ctx.library || '',
    }
  }

  function setQuery(q) {
    query.value = q
  }

  function setLibrary(value) {
    library.value = normalizeLibrary(value)
  }

  // The posts this browser has seen, as last answered by the server or changed
  // here: a post page starts from it instead of blank, then asks the server
  // anyway. The server lists and opens posts with the same fields.
  const known = new Map()
  const deleted = new Set()
  let gridIds = new Set()
  let walk = createResultWalk()

  function rememberPost(post) {
    if (!post?.id) return
    known.delete(post.id)
    known.set(post.id, toRaw(post))
    if (known.size > MOST_KNOWN_POSTS) forgetOldest()
  }

  function forgetOldest() {
    for (const id of known.keys()) {
      if (gridIds.has(id) || walk.has(id)) continue
      known.delete(id)
      return
    }
  }

  function knownPost(id) {
    return known.get(Number(id)) || null
  }

  function forgetPost(id) {
    known.delete(Number(id))
    deleted.add(Number(id))
  }

  // The grid's page, in its order. `found` tells how to get the pages around it
  // (see createResultWalk).
  function rememberGrid(posts, found) {
    const ids = (posts || []).map((post) => post.id)
    gridIds = new Set(ids)
    walk = createResultWalk(ids, found)
    deleted.clear()
    for (const post of posts || []) rememberPost(post)
  }

  // The grid's page with what changed on post pages since: edits, deletions.
  function withChanges(posts) {
    return posts.filter((post) => !deleted.has(post.id)).map((post) => known.get(post.id) || post)
  }

  // The posts beside this one in the grid and the pages loaded around it; null
  // where those end, or when the post is not on them. The server has the last
  // word on both.
  function gridNeighbors(id) {
    const ids = walk.ids()
    const index = ids.indexOf(Number(id))
    const from = (position, step) => {
      while (deleted.has(ids[position])) position += step
      return ids[position] ?? null
    }
    return index < 0 ? { prev: null, next: null } : { prev: from(index - 1, -1), next: from(index + 1, 1) }
  }

  // For a visitor stepping forward (1) or back (-1) who has come to this post:
  // makes sure the results go on. True when more of them are known now.
  async function loadAhead(id, step) {
    const asked = walk
    const posts = await asked.loadAhead(Number(id), step)
    if (!posts || asked !== walk) return false
    // What is known already may have been changed here since the server read it.
    for (const post of posts) {
      if (!known.has(post.id) && !deleted.has(post.id)) rememberPost(post)
    }
    return true
  }

  // Someone else may sign in next.
  function forgetEverything() {
    known.clear()
    deleted.clear()
    rememberGrid([])
    query.value = ''
    library.value = ''
    setBrowseContext({})
  }

  return {
    query,
    library,
    browseContext,
    setBrowseContext,
    setQuery,
    setLibrary,
    rememberPost,
    knownPost,
    forgetPost,
    rememberGrid,
    withChanges,
    gridNeighbors,
    loadAhead,
    forgetEverything,
  }
})
