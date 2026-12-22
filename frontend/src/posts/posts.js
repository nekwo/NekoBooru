import { defineStore } from 'pinia'
import { ref, toRaw } from 'vue'

// Enough for a full page of results and a long walk through posts; the ones
// seen longest ago go first.
const MOST_KNOWN_POSTS = 1000

export const usePostsStore = defineStore('posts', () => {
  const query = ref('')

  // Effective browse context (the exact query/sort/order the grid last fetched,
  // including safety exclusions) so the post view can navigate prev/next through
  // the same filtered, sorted set the user is looking at.
  const browseContext = ref({ query: '', sort: 'date', order: 'desc' })
  function setBrowseContext(ctx) {
    browseContext.value = {
      query: ctx.query || '',
      sort: ctx.sort || 'date',
      order: ctx.order || 'desc',
    }
  }

  function setQuery(q) {
    query.value = q
  }

  // The posts this browser has seen, as last answered by the server or changed
  // here: a post page starts from it instead of blank, then asks the server
  // anyway. The server lists and opens posts with the same fields.
  const known = new Map()
  const deleted = new Set()
  let gridIds = []

  function rememberPost(post) {
    if (!post?.id) return
    known.delete(post.id)
    known.set(post.id, toRaw(post))
    if (known.size > MOST_KNOWN_POSTS) known.delete(known.keys().next().value)
  }

  function knownPost(id) {
    return known.get(Number(id)) || null
  }

  function forgetPost(id) {
    known.delete(Number(id))
    deleted.add(Number(id))
  }

  // The grid's page, in its order.
  function rememberGrid(posts) {
    gridIds = (posts || []).map((post) => post.id)
    deleted.clear()
    for (const post of posts || []) rememberPost(post)
  }

  // The grid's page with what changed on post pages since: edits, deletions.
  function withChanges(posts) {
    return posts.filter((post) => !deleted.has(post.id)).map((post) => known.get(post.id) || post)
  }

  // The posts beside this one in the grid; null where the page ends, or when
  // the post is not on it. The server has the last word on both.
  function gridNeighbors(id) {
    const index = gridIds.indexOf(Number(id))
    const at = (position) => (index < 0 ? null : gridIds[position] ?? null)
    return { prev: at(index - 1), next: at(index + 1) }
  }

  // Someone else may sign in next.
  function forgetEverything() {
    known.clear()
    deleted.clear()
    gridIds = []
    query.value = ''
    setBrowseContext({})
  }

  return {
    query,
    browseContext,
    setBrowseContext,
    setQuery,
    rememberPost,
    knownPost,
    forgetPost,
    rememberGrid,
    withChanges,
    gridNeighbors,
    forgetEverything,
  }
})
