import { computed, ref, unref, watch, nextTick } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { useAuthStore } from '../account'
import { api } from '../api'
import {
  DEFAULT_PER_PAGE,
  DEFAULT_SORT,
  PER_PAGE_DEFAULT,
  PER_PAGE_OPTIONS,
  hiddenRatings,
  libraryPageUrl,
  libraryPerPage,
  loadPerPage,
  loadSafetyFilter,
  normalizePerPage,
  pageNumber,
  savePerPage,
  saveSafetyFilter,
  takeEarlyAnswer,
  usePostsStore,
} from '../posts'

// The home grid's search state: query + whose library + safety filter + sort +
// pagination, kept in sync with the route and localStorage.

// Route query keys that are not the library search's business: the booru
// source picker rewrites them, and that must not refetch the library page.
const FOREIGN_QUERY_KEYS = new Set(['sources', 'layout'])

function onlyForeignKeysChanged(next = {}, previous = {}) {
  const keys = new Set([...Object.keys(next), ...Object.keys(previous)])
  let foreign = false
  for (const key of keys) {
    if (String(next[key] ?? '') === String(previous[key] ?? '')) continue
    if (!FOREIGN_QUERY_KEYS.has(key)) return false
    foreign = true
  }
  return foreign
}

function queryChanged(next = {}, previous = {}) {
  const keys = new Set([...Object.keys(next), ...Object.keys(previous)])
  return [...keys].some((key) => String(next[key] ?? '') !== String(previous[key] ?? ''))
}

function failureText(error) {
  if (error?.kind === 'network') return 'NekoBooru\'s server is not answering.'
  if (error?.status >= 500) return `The server could not finish the search (error ${error.status}).`
  if (error?.kind === 'http') return `The server refused the search: ${error.message}`
  return 'The server\'s answer could not be read.'
}

// `offerDefaultPerPage` (ref or boolean): whether the dropdown lists
// "Default". Without it the dropdown reads exactly as it always has.
export function usePostBrowser({ offerDefaultPerPage = false } = {}) {
  const route = useRoute()
  const router = useRouter()
  const auth = useAuthStore()
  const postsStore = usePostsStore()

  const sortBy = ref(DEFAULT_SORT.sort)
  const sortOrder = ref(DEFAULT_SORT.order)
  const page = ref(1)
  const perPage = ref(loadPerPage())
  const safetyFilter = ref(loadSafetyFilter())

  // What the library request asks for, and what the boorus are asked for
  // (null = each booru's own page size).
  const libraryLimit = computed(() => libraryPerPage(perPage.value))
  const remoteLimit = computed(() => (perPage.value === PER_PAGE_DEFAULT ? null : perPage.value))
  const perPageChoices = computed(() => (unref(offerDefaultPerPage) ? [PER_PAGE_DEFAULT, ...PER_PAGE_OPTIONS] : PER_PAGE_OPTIONS))
  // The dropdown's model: "Default" shows as 42 while it is not offered.
  const perPageModel = computed({
    get: () => (perPageChoices.value.includes(perPage.value) ? perPage.value : libraryLimit.value),
    set: (value) => { perPage.value = value },
  })

  const posts = ref([])
  const total = ref(0)
  const pages = ref(0)
  const loading = ref(false)
  const error = ref('') // Why there are no posts to show; '' when the search worked.
  const pendingScrollTop = ref(false)

  // The search in flight. A newer one aborts it, so a slow earlier search can
  // never land on top of newer results.
  let postsAbort = null

  function currentSearch() {
    const hide = hiddenRatings(safetyFilter.value)
    return {
      query: postsStore.query,
      page: page.value,
      limit: libraryLimit.value,
      sort: sortBy.value,
      order: sortOrder.value,
      ...(hide && { hide }),
      ...(postsStore.library && { library: postsStore.library }),
    }
  }

  function askServer({ query, ...rest }, controller) {
    return api.getPosts({ q: query, ...rest }, controller.signal)
  }

  function showResult(search, result) {
    error.value = ''
    postsStore.rememberGrid(result.results, { search, total: result.total, pages: result.pages })
    total.value = result.total
    pages.value = result.pages
  }

  // What the previous search found is not what this one was about.
  function showFailure(failure) {
    error.value = failureText(failure)
    posts.value = []
    postsStore.rememberGrid([])
    total.value = 0
    pages.value = 0
  }

  async function fetchPosts() {
    postsAbort?.abort()
    const controller = new AbortController()
    postsAbort = controller
    loading.value = true
    error.value = ''
    try {
      const search = currentSearch()

      // Remember exactly what we're showing so the post view can step prev/next
      // through this same filtered, sorted set.
      postsStore.setBrowseContext(search)

      const result = await takeEarlyAnswer(libraryPageUrl(search)) || await askServer(search, controller)
      if (controller !== postsAbort) return

      posts.value = result.results
      showResult(search, result)
    } catch (e) {
      if (controller !== postsAbort) return
      console.error('Failed to fetch posts:', e)
      showFailure(e)
    } finally {
      if (controller !== postsAbort) return
      loading.value = false
      if (pendingScrollTop.value) {
        pendingScrollTop.value = false
        await nextTick()
        scrollToTop()
      }
    }
  }

  // The grid was kept while a post was open. What changed on post pages shows at
  // once; the server is then asked for the same page without dimming the grid.
  // The list is changed in place: it is still the same page, so the grid keeps
  // its place and only redraws cards that differ.
  async function refreshKeptPosts() {
    replaceInPlace(postsStore.withChanges(posts.value))
    if (loading.value) return // A new search is on its way already.
    const controller = new AbortController()
    postsAbort = controller
    try {
      const search = currentSearch()
      const result = await askServer(search, controller)
      if (controller !== postsAbort) return
      replaceInPlace(result.results)
      showResult(search, result)
    } catch {
      // The kept grid stays; BackendStatus tells when the server is gone.
    }
  }

  function replaceInPlace(fresh) {
    const same = fresh.length === posts.value.length
      && fresh.every((post, index) => JSON.stringify(post) === JSON.stringify(posts.value[index]))
    if (!same) posts.value.splice(0, posts.value.length, ...fresh)
  }

  // Somebody's library was accepted or declined while the grid is open.
  watch(() => auth.user?.sharedWithMe?.join('\n'), () => {
    if (auth.user) refreshKeptPosts()
  })

  // Seed the search state from the initial route (called on mount).
  function applyInitialRoute() {
    postsStore.setLibrary(route.query.library)
    if (route.query.q) {
      postsStore.setQuery(route.query.q)
    }
    if (route.query.limit) {
      perPage.value = normalizePerPage(route.query.limit)
    }
    if (route.query.page) {
      page.value = pageNumber(route.query.page)
    }
  }

  function onSafetyChange() {
    saveSafetyFilter(safetyFilter.value)
    showFirstPage(route.query.limit)
  }

  function onPerPageChange() {
    perPage.value = normalizePerPage(perPage.value)
    savePerPage(perPage.value)
    requestScrollToTop()
    showFirstPage(libraryLimit.value === DEFAULT_PER_PAGE ? undefined : perPage.value)
  }

  // Other posts are asked for: from page 1, in the address as well, whose change asks the server.
  function showFirstPage(limit) {
    page.value = 1
    const query = { ...route.query, page: undefined, limit }
    if (queryChanged(query, route.query)) router.push({ query })
    else fetchPosts()
  }

  function onPageChange(newPage) {
    page.value = newPage
    requestScrollToTop()
    router.push({
      query: {
        ...route.query,
        page: newPage > 1 ? newPage : undefined,
        limit: libraryLimit.value === DEFAULT_PER_PAGE ? undefined : perPage.value,
      }
    })
  }

  function requestScrollToTop() {
    pendingScrollTop.value = true
  }

  function scrollToTop() {
    window.scrollTo({ top: 0, behavior: 'auto' })
  }

  function updateLocalPost(postId, data) {
    const index = posts.value.findIndex((post) => post.id === postId)
    if (index === -1) return
    posts.value[index] = {
      ...posts.value[index],
      ...data,
    }
    postsStore.rememberPost(posts.value[index])
  }

  // The home view stays alive behind a booru post page (KeptRouterView), so
  // only this route's own queries count, compared with the last one handled:
  // leaving for another page and coming back to the same query is no change.
  const ownRouteName = route.name
  let handledQuery = { ...route.query }
  watch(
    () => route.query,
    (newQuery) => {
      if (route.name !== ownRouteName) return
      const previous = handledQuery
      handledQuery = { ...newQuery }
      if (onlyForeignKeysChanged(newQuery, previous) || !queryChanged(newQuery, previous)) return
      if (newQuery.q !== postsStore.query) {
        postsStore.setQuery(newQuery.q || '')
      }
      postsStore.setLibrary(newQuery.library)
      if (newQuery.page) {
        page.value = pageNumber(newQuery.page)
      } else {
        page.value = 1
      }
      if (newQuery.limit) {
        perPage.value = normalizePerPage(newQuery.limit)
      }
      fetchPosts()
    }
  )

  return {
    sortBy,
    sortOrder,
    page,
    perPage,
    perPageOptions: PER_PAGE_OPTIONS,
    perPageChoices,
    perPageModel,
    libraryLimit,
    remoteLimit,
    safetyFilter,
    posts,
    total,
    pages,
    loading,
    error,
    fetchPosts,
    refreshKeptPosts,
    applyInitialRoute,
    onSafetyChange,
    onPerPageChange,
    onPageChange,
    updateLocalPost,
  }
}
