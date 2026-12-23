// A published booru as a visitor walks through it. The address holds the search,
// the page and the opened post; this follows it and asks only the public API.
import { computed, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { publicBooruApi } from '../api'

const PER_PAGE = 60

export function usePublicBooru() {
  const route = useRoute()
  const router = useRouter()

  const name = computed(() => String(route.params.name))
  const query = computed(() => String(route.query.q || ''))
  const page = computed(() => Math.max(1, Number.parseInt(route.query.page, 10) || 1))
  const postId = computed(() => (route.query.post ? String(route.query.post) : ''))

  const booru = ref(null)
  // { posts, total, page, pages } of the search in the address.
  const found = ref(null)
  const post = ref(null)
  const loading = ref(false)
  // Why there is nothing to show: { kind: 'no-booru' | 'no-post' | 'busy' | 'search' | 'failed', message, seconds }
  const problem = ref(null)

  const at = (changes) => ({ name: 'public-booru', params: { name: name.value }, query: { ...route.query, ...changes } })
  const searchFor = (q) => ({ name: 'public-booru', params: { name: name.value }, query: q ? { q } : {} })
  const addressOf = (one) => router.resolve(at({ post: one.id })).href

  function problemFrom(error, { missing }) {
    if (error.status === 404) return { kind: missing }
    if (error.status === 429) return { kind: 'busy', seconds: Math.max(1, Math.ceil((error.retryAfterMs || 10_000) / 1000)) }
    // 422: not even the number of a post, or a page far beyond the last.
    if (error.status === 422) return { kind: missing === 'no-post' ? missing : 'search' }
    if (error.status === 400) return { kind: 'search', message: error.message }
    return { kind: 'failed' }
  }

  // One attempt at everything the address needs that is not here yet. Whatever was
  // asked for an address left behind is dropped.
  let latest = 0
  async function load() {
    const asked = ++latest
    problem.value = null
    let missing = 'no-booru'
    loading.value = true
    const asking = booru.value ? Promise.resolve(booru.value) : publicBooruApi.getBooru(name.value)
    try {
      const wanted = { name: name.value, q: query.value, page: page.value }
      const listed = found.value?.posts.find(({ id }) => String(id) === postId.value)
      // A link to one post does not need the whole page of pictures behind it.
      const needsList = !postId.value && JSON.stringify(found.value?.asked) !== JSON.stringify(wanted)
      const [about, list, one] = await Promise.all([
        asking,
        needsList ? publicBooruApi.getPosts(name.value, { ...wanted, limit: PER_PAGE }) : null,
        !postId.value ? null : listed || publicBooruApi.getPost(name.value, postId.value).catch((error) => {
          if ([404, 422].includes(error.status)) missing = 'no-post'
          throw error
        }),
      ])
      if (asked !== latest) return
      booru.value = about
      if (list) found.value = { ...list, asked: wanted }
      post.value = one
    } catch (error) {
      // Only the post or this search may be the trouble: the booru itself tells.
      const about = await asking.catch(() => null)
      if (asked !== latest) return
      booru.value = about
      post.value = null
      problem.value = problemFrom(error, { missing: about ? missing : 'no-booru' })
    } finally {
      if (asked === latest) loading.value = false
    }
  }

  watch(name, () => {
    booru.value = null
    found.value = null
  })
  watch([name, query, page, postId], load, { immediate: true })

  const place = computed(() => (post.value ? (found.value?.posts || []).findIndex(({ id }) => id === post.value.id) : -1))
  const hasPrevious = computed(() => place.value >= 0 && (place.value > 0 || page.value > 1))
  const hasNext = computed(() => place.value >= 0 && (place.value < found.value.posts.length - 1 || page.value < found.value.pages))

  // The post before or after this one, on the neighbouring page if need be.
  async function step(by) {
    if (loading.value || !(by > 0 ? hasNext.value : hasPrevious.value)) return
    const next = found.value.posts[place.value + by]
    if (next) return router.replace(at({ post: next.id }))
    const wanted = { name: name.value, q: query.value, page: page.value + by }
    const asked = latest
    loading.value = true
    try {
      const list = await publicBooruApi.getPosts(name.value, { ...wanted, limit: PER_PAGE })
      const there = by > 0 ? list.posts[0] : list.posts.at(-1)
      if (!there || asked !== latest) return
      found.value = { ...list, asked: wanted }
      await router.replace(at({ page: wanted.page > 1 ? wanted.page : undefined, post: there.id }))
    } catch (error) {
      if (asked === latest) problem.value = problemFrom(error, { missing: 'no-booru' })
    } finally {
      if (asked === latest) loading.value = false
    }
  }

  return {
    name, query, page, postId, booru, found, post, loading, problem,
    hasPrevious, hasNext, step, load, addressOf, searchFor,
    open: (one) => router.push(at({ post: one.id })),
    close: () => router.push(at({ post: undefined })),
    goToPage: (to) => router.push(at({ page: to > 1 ? to : undefined, post: undefined })),
    search: (q) => router.push(searchFor(q)),
  }
}
