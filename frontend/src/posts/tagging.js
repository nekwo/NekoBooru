// Posts that were saved before the AI looked at them: how far it is with each, and
// the post again once it has its tags. Nothing else on the page is loaded anew.
import { defineStore } from 'pinia'
import { reactive, shallowRef, watch } from 'vue'
import api from '../api'
import { mayDo, useAuthStore } from '../account'
import { serverTime } from '../ui'
import { mayEdit } from './mayEdit.js'
import { usePostsStore } from './posts.js'

const FIRST_PAUSE_MS = 2000
const LONGEST_PAUSE_MS = 15_000
const MOST_IDS = 200 // in one address
const RECENT_MS = 24 * 60 * 60 * 1000

const isComing = (state) => state === 'waiting' || state === 'running'

export const useTaggingStore = defineStore('tagging', () => {
  // { [postId]: { state: 'waiting' | 'running' | 'failed', message } }; a post that has its tags is not in here.
  const states = reactive({})
  // The post tagged last, as the server has it now. Watch it with { flush: 'sync' }: the next may follow at once.
  const tagged = shallowRef(null)

  // Told again when tagged also if no list has the post.
  const wanted = new Set()
  const asked = new Set()
  let timer = null
  let pause = FIRST_PAUSE_MS

  const coming = () => Object.keys(states).filter((id) => isComing(states[id].state))

  // `state` as the server answered when it saved the post.
  function follow(postId, state) {
    if (!postId || !isComing(state)) return
    wanted.add(Number(postId))
    states[postId] = { state, message: null }
    pause = FIRST_PAUSE_MS
    schedule()
  }

  // For posts that come into view: those that may still wait, saved by the extension for example.
  async function look(posts) {
    if (!mayDo('useAi')) return
    const ids = posts
      .filter((post) => mayEdit(post) && !asked.has(post.id) && Date.now() - serverTime(post.createdAt) < RECENT_MS)
      .map((post) => post.id)
    await lookAt(ids)
  }

  // For one post on its own page, however old.
  async function lookAt(ids) {
    for (const id of ids) asked.add(id)
    try {
      await ask(ids)
    } catch { /* A server too old to know, or gone: then nothing is said about tags. */ }
    schedule()
  }

  // Resolves to whether anything is different now.
  async function ask(ids) {
    let changed = false
    for (let from = 0; from < ids.length; from += MOST_IDS) {
      const some = ids.slice(from, from + MOST_IDS)
      const { posts } = await api.getTagging(some)
      for (const id of some) changed = await settle(id, posts?.[id]) || changed
    }
    return changed
  }

  async function settle(id, now) {
    const before = states[id]?.state
    if (now && now.state !== 'done') states[id] = now
    else delete states[id]
    if (isComing(before) && !states[id]) await showTags(Number(id))
    return before !== states[id]?.state
  }

  async function showTags(id) {
    const posts = usePostsStore()
    if (!wanted.delete(id) && !posts.knownPost(id)) return
    try {
      const post = await api.getPost(id)
      posts.rememberPost(post)
      tagged.value = post
    } catch { /* Deleted meanwhile, or shown when it is next loaded. */ }
  }

  function schedule() {
    if (timer || !coming().length) return
    timer = setTimeout(async () => {
      let changed = false
      try {
        if (!document.hidden) changed = await ask(coming())
      } catch { /* Asked again after the pause. */ }
      pause = changed ? FIRST_PAUSE_MS : Math.min(LONGEST_PAUSE_MS, pause * 1.5)
      timer = null
      schedule()
    }, pause)
  }

  async function tryAgain(postId) {
    const { posts } = await api.retryTagging([postId])
    if (posts?.[postId]) states[postId] = posts[postId]
    wanted.add(Number(postId))
    pause = FIRST_PAUSE_MS
    schedule()
  }

  // What one account saved is nothing for the next.
  const auth = useAuthStore()
  watch(() => auth.user?.id, () => {
    clearTimeout(timer)
    timer = null
    wanted.clear()
    asked.clear()
    for (const id of Object.keys(states)) delete states[id]
    tagged.value = null
  })

  return { states, tagged, follow, look, lookAt, tryAgain }
})
