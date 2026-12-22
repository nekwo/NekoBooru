// The posts before and after the one on the page, and getting both ready so
// that stepping to them shows their picture at once.
import { ref } from 'vue'
import api from '../api'
import { usePostsStore } from '../posts'

// A bigger file is only downloaded when its post is opened.
const LARGEST_PRELOAD_BYTES = 20 * 1024 * 1024
const VIDEOS = ['.webm', '.mp4']

export function usePostNeighbors() {
  const postsStore = usePostsStore()
  const prevId = ref(null)
  const nextId = ref(null)
  let shownId = null
  // Post id -> its preloading picture; holding it keeps it in the browser's memory.
  let pictures = new Map()

  // The grid knows them already; the server answers for its edges, for posts
  // opened from elsewhere, and for what changed since.
  async function showNeighbors(postId) {
    shownId = postId
    use(postsStore.gridNeighbors(postId))
    try {
      const ctx = postsStore.browseContext || {}
      const result = await api.getPostNeighbors(postId, {
        q: ctx.query || '',
        sort: ctx.sort || 'date',
        order: ctx.order || 'desc',
      })
      if (postId === shownId) use(result)
    } catch (e) {
      // Navigation is a convenience; ignore failures (e.g. direct deep link).
    }
  }

  function use({ prev, next }) {
    prevId.value = prev
    nextId.value = next
    const wanted = new Set([Number(shownId), prev, next])
    for (const [id, picture] of pictures) {
      if (wanted.has(id)) continue
      if (!picture.complete) picture.src = '' // Stops the download.
      pictures.delete(id)
    }
    getReady(next)
    getReady(prev)
  }

  async function getReady(id) {
    if (id == null || pictures.has(id)) return
    let post = postsStore.knownPost(id)
    if (!post) {
      post = await api.getPost(id).catch(() => null)
      if (!post) return
      // Opened (and perhaps edited) in the meantime: that answer is newer.
      if (!postsStore.knownPost(id)) postsStore.rememberPost(post)
    }
    if (![prevId.value, nextId.value].includes(id) || pictures.has(id)) return
    const picture = new Image()
    picture.fetchPriority = 'low'
    picture.src = isLight(post) ? post.contentUrl : post.thumbUrl
    pictures.set(id, picture)
  }

  function isLight(post) {
    return !VIDEOS.includes(post.extension) && !(post.fileSize > LARGEST_PRELOAD_BYTES)
      && !navigator.connection?.saveData
  }

  function leaveNeighbors() {
    shownId = null
    use({ prev: null, next: null })
    pictures = new Map()
  }

  return { prevId, nextId, showNeighbors, leaveNeighbors }
}
