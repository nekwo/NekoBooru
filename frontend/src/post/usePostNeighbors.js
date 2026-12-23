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
  let staying = false
  let askedAbout = null
  let answeredAbout = null
  // Post id -> its preloading picture; holding it keeps it in the browser's memory.
  let pictures = new Map()

  // The grid and the pages loaded around it know them already. Where those end,
  // and for a post opened from elsewhere, the server is asked at once: a held
  // arrow key would stop there.
  function showNeighbors(postId) {
    const step = { [prevId.value]: -1, [nextId.value]: 1 }[postId]
    shownId = postId
    staying = false
    askedAbout = null
    answeredAbout = null
    const inGrid = postsStore.gridNeighbors(postId)
    use(inGrid)
    if (inGrid.prev == null || inGrid.next == null) askServer()
    if (step) goOn(step)
  }

  // Stepping that way goes on from what the browser knows: the next page of
  // results is loaded before it is reached.
  async function goOn(step) {
    if (!await postsStore.loadAhead(shownId, step) || answeredAbout === shownId) return
    const { prev, next } = postsStore.gridNeighbors(shownId)
    use({ prev: prevId.value ?? prev, next: nextId.value ?? next })
  }

  // The page stays on this post: its neighbours are made ready, and the server
  // tells what changed since the grid was loaded.
  function stayAtNeighbors() {
    staying = true
    getBothReady()
    if (askedAbout !== shownId) askServer()
  }

  async function askServer() {
    const postId = shownId
    askedAbout = postId
    try {
      const ctx = postsStore.browseContext || {}
      const result = await api.getPostNeighbors(postId, {
        q: ctx.query || '',
        sort: ctx.sort || 'date',
        order: ctx.order || 'desc',
        ...(ctx.hide && { hide: ctx.hide }),
        ...(ctx.library && { library: ctx.library }),
      })
      if (postId !== shownId) return
      answeredAbout = postId
      use(result)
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
    getBothReady()
  }

  function getBothReady() {
    getReady(nextId.value)
    getReady(prevId.value)
  }

  async function getReady(id) {
    if (!staying || id == null || pictures.has(id)) return
    let post = postsStore.knownPost(id)
    if (!post) {
      post = await api.getPost(id).catch(() => null)
      if (!post) return
      // Opened (and perhaps edited) in the meantime: that answer is newer.
      if (!postsStore.knownPost(id)) postsStore.rememberPost(post)
    }
    if (!staying || ![prevId.value, nextId.value].includes(id) || pictures.has(id)) return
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

  return { prevId, nextId, showNeighbors, stayAtNeighbors, leaveNeighbors }
}
