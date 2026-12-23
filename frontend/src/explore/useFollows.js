// The searches this account follows on its saved boorus, and the posts that are new
// in them. The server looks about once an hour; this only reads what it found.
import { computed, ref } from 'vue'
import { savedBoorusApi } from '../api'
import { useSavedBoorusStore } from '../boorus'
import { inWords } from './refusals.js'

export function useFollows() {
  const saved = useSavedBoorusStore()
  const state = ref('loading') // 'loading', 'ready' or 'failed'
  const problem = ref('')
  const busy = ref(false)
  const follows = ref([])
  const found = ref({ posts: [], page: 1, pages: 0 })

  const booruOf = ({ booruId }) => saved.boorus.find(({ id }) => id === booruId)
  const total = computed(() => follows.value.reduce((sum, follow) => sum + (follow.newCount || 0), 0))

  async function read(page = 1) {
    const [searches, posts] = await Promise.all([savedBoorusApi.getFollows(), savedBoorusApi.getNew(page)])
    follows.value = searches.follows || searches
    found.value = { page, pages: posts.pages || 0, posts: posts.posts || [] }
  }

  async function load() {
    state.value = 'loading'
    problem.value = ''
    try {
      await Promise.all([read(), saved.load()])
      state.value = 'ready'
    } catch (error) {
      problem.value = inWords(error)
      state.value = 'failed'
    }
  }

  // Does something on the server, then shows what holds now. True when it worked.
  async function change(what) {
    if (busy.value) return false
    busy.value = true
    problem.value = ''
    try {
      await what()
      return true
    } catch (error) {
      problem.value = inWords(error)
      return false
    } finally {
      busy.value = false
    }
  }

  return {
    state, problem, busy, follows, found, total, booruOf, load,
    turnTo: (page) => change(() => read(page)),
    follow: (booruId, q) => change(async () => { await savedBoorusApi.follow(booruId, q); await read() }),
    unfollow: ({ id }) => change(async () => { await savedBoorusApi.unfollow(id); await read() }),
    markSeen: (follow) => change(async () => { await savedBoorusApi.markSeen(follow?.id ?? null); await read() }),
  }
}
