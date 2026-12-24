import { computed, onUnmounted, reactive, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { api } from '../../api'
import { useAuthStore } from '../../account'
import {
  addBooruTags,
  useBooruPostContextStore,
  useRemoteSourcesStore,
  useRemoteResults,
  LIBRARY_SOURCE,
  SITES,
  idTagFor,
  libraryKey,
  makeKey,
  siteById,
} from '../../boorus'
import { MY_LIBRARY, libraryOf, usePostsStore, useTaggingStore } from '../../posts'

// The home view's booru search wiring (sections 4.2 and 4.5 of
// docs/booru-search-plan.md): which sources are ticked, the remote search
// that follows the library's query/rating/sort/page-size, the grid entries the
// selection walks, and opening a post on the booru post page. With booru search off for this
// user (`canBrowseBoorus` false) or nothing remote ticked, `remoteActive` is
// false and the home view renders exactly what it always has.

// '<site>_<id>' as the library stores it (lower-cased, so Sankaku's mixed-case
// ids only match through idTagFor()).
const ID_TAG = new RegExp(`^(${SITES.map((site) => site.id).join('|')})_([a-z0-9_-]+)$`)

/**
 * useHomeBooruSearch({ browser, results })
 * `browser` is usePostBrowser()'s return; `results` defaults to a fresh
 * useRemoteResults({ api }). Call start() once the browser has read the route.
 */
export function useHomeBooruSearch({ browser, results = useRemoteResults({ api }) }) {
  const auth = useAuthStore()
  const store = useRemoteSourcesStore()
  const postsStore = usePostsStore()
  const route = useRoute()
  const router = useRouter()
  const postContext = useBooruPostContextStore()

  const enabled = computed(() => auth.canBrowseBoorus)
  const remoteActive = computed(() => enabled.value && store.remoteSites.length > 0)
  const libraryShown = computed(() => !enabled.value || store.libraryTicked)
  const layout = computed(() => (remoteActive.value && store.layout === 'interleaved' ? 'interleaved' : 'grouped'))
  let started = false

  // Booru id tags on the library page -> the library post carrying them.
  const libraryIdTags = computed(() => {
    const found = new Map()
    if (!remoteActive.value || !libraryShown.value) return found
    for (const post of browser.posts.value || []) {
      if (post.sharedBy) continue // Not yours: the booru's post stays there to import.
      for (const tag of post.tags || []) {
        const name = String(tag ?? '').toLowerCase()
        if (ID_TAG.test(name) && !found.has(name)) found.set(name, post.id)
      }
    }
    return found
  })

  // The keys those tags name, for the results composable's own hiding.
  function hiddenKeys() {
    const keys = new Set()
    for (const name of libraryIdTags.value.keys()) {
      const [, site, id] = name.match(ID_TAG)
      keys.add(makeKey(site, id))
    }
    return keys
  }

  // Interleaved feed minus remote duplicates of library posts on this page.
  const feed = computed(() => {
    const posts = results.interleaved.value
    const tags = libraryIdTags.value
    return tags.size ? posts.filter((post) => !tags.has(idTagFor(post))) : posts
  })

  function inLibraryPostId(post) {
    if (!post) return null
    const found = results.inLibrary.get(post.key)
    return (found && !found.shared ? found.postId : null) ?? libraryIdTags.value.get(idTagFor(post)) ?? null
  }

  // Your copy's own thumbnail: a video's is another frame than the booru's, and
  // the same post would look like two.
  function libraryThumbUrl(post) {
    const id = inLibraryPostId(post)
    if (!id) return null
    return libraryPostById(id)?.thumbUrl || results.inLibrary.get(post.key)?.thumbUrl || null
  }

  function sharedPostId(post) {
    const found = results.inLibrary.get(post?.key)
    return found?.shared ? found.postId : null
  }

  // Grid order for the selection: library page first, then each section (or
  // the interleaved feed, one group so a shift-range follows the grid).
  const entries = computed(() => {
    const list = []
    const mixed = layout.value === 'interleaved'
    if (libraryShown.value) {
      for (const post of browser.posts.value || []) {
        list.push({ key: libraryKey(post.id), group: mixed ? 'feed' : LIBRARY_SOURCE, item: post })
      }
    }
    if (!remoteActive.value) return list
    if (mixed) {
      for (const post of feed.value) list.push({ key: post.key, group: 'feed', item: post })
      return list
    }
    for (const site of results.order.value) {
      for (const post of results.sections[site]?.posts || []) list.push({ key: post.key, group: site, item: post })
    }
    return list
  })

  function searchArgs() {
    return {
      query: postsStore.query,
      options: {
        safety: { ...browser.safetyFilter.value },
        sort: browser.sortBy.value,
        order: browser.sortOrder.value,
      },
      sites: [...store.sources],
      hiddenKeys: hiddenKeys(),
      limit: browser.remoteLimit.value,
      siteSafety: JSON.parse(JSON.stringify(store.ratings)),
    }
  }

  function stopRemote() {
    results.cancelScheduledSearch()
    if (results.order.value.length) results.search({ sites: [] })
  }

  // Changing the query, a rating checkbox, the sort, the page size or a tick
  // re-searches after the composable's 500 ms debounce.
  watch(
    () => [
      remoteActive.value,
      postsStore.query,
      JSON.stringify(browser.safetyFilter.value),
      browser.sortBy.value,
      browser.sortOrder.value,
      store.sources.join(','),
      browser.remoteLimit.value,
      JSON.stringify(store.ratings),
    ],
    () => {
      if (!started) return
      if (!remoteActive.value) return stopRemote()
      results.scheduleSearch(searchArgs())
    },
  )

  // Another URL with other ?sources/?layout/?ratings, or without: follow it. The name,
  // because this view is kept while a post is open.
  watch(
    () => [route.name, route.query.sources, route.query.layout, route.query.ratings],
    () => {
      if (!started || !enabled.value || route.name !== 'home') return
      const wanted = store.toRouteQuery()
      if (['sources', 'layout', 'ratings'].every((key) => (route.query[key] ?? undefined) === wanted[key])) return
      store.fromRoute(route.query)
    },
  )

  // Booru search may be switched on for this user after the view mounted.
  watch(enabled, (on) => {
    if (on && started) begin()
    else if (!on) stopRemote()
  })

  function begin() {
    store.fromRoute(route.query)
    if (remoteActive.value) results.search(searchArgs())
  }

  // Called by the home view after usePostBrowser has read the route.
  function start() {
    started = true
    if (enabled.value) begin()
  }

  // --- The booru post page (route booru-post) ---
  // A booru post opens on the post page, which gets the posts of the section
  // (or the interleaved feed) it was opened from for its Prev / Next.
  function openPost(key) {
    const post = results.postByKey(key)
    if (!post) return
    const list = layout.value === 'interleaved' ? feed.value : results.sections[post.site]?.posts || []
    postContext.open(list.some((entry) => entry.key === key) ? list : [post], inLibraryPostId)
    router.push({ name: 'booru-post', params: { site: post.site, id: post.id } })
  }

  // --- Posts imported from a booru (4.4) ---
  // An imported post is usually not on the current library page; the batch
  // tools resolve selected library posts through libraryPostById().
  const importedPosts = reactive(new Map())

  function libraryPostById(id) {
    return (browser.posts.value || []).find((post) => post.id === id) || importedPosts.get(id) || null
  }

  // The batch tools' updateLocalPost: patch the page post and the imported one.
  function updateLibraryPost(postId, data) {
    browser.updateLocalPost(postId, data)
    const imported = importedPosts.get(postId)
    if (imported) importedPosts.set(postId, { ...imported, ...data })
  }

  const tagging = useTaggingStore()
  watch(() => tagging.tagged, (post) => { if (post) updateLibraryPost(post.id, post) }, { flush: 'sync' })

  // `prepend`: a newly created post, shown at the top of page 1 of a
  // newest-first library listing so the user sees it arrive, if that shows the
  // library it went to.
  function rememberLibraryPost(post, { prepend = false } = {}) {
    const id = Number(post?.id)
    if (!id) return
    importedPosts.set(id, post)
    const posts = browser.posts.value || []
    const newestFirst = browser.sortBy.value === 'date' && browser.sortOrder.value === 'desc' && browser.page.value === 1
    const itsShown = ['', post.sharedBy ? libraryOf(post.sharedBy) : MY_LIBRARY].includes(postsStore.library)
    if (prepend && libraryShown.value && itsShown && newestFirst && !posts.some((entry) => entry.id === id)) {
      browser.posts.value = [post, ...posts]
    }
  }

  // --- Update tags: a page's booru posts that are in your library ---
  let disposed = false
  const copiesOf = (posts) => posts
    .map((post) => ({ post, postId: inLibraryPostId(post) }))
    .filter(({ postId }) => postId)

  async function updateTags(copies, onProgress) {
    const result = await addBooruTags(copies, {
      api,
      onProgress,
      onUpdated: (post) => updateLibraryPost(post.id, post),
      stopped: () => disposed,
    })
    // They may be found by this search now.
    if (result.updated && libraryShown.value && !disposed) browser.fetchPosts()
    return result
  }

  const resultCountLabel = computed(() => {
    if (libraryShown.value && browser.error.value) return 'Posts not loaded'
    if (libraryShown.value) return `${browser.total.value} posts found`
    const count = results.order.value.reduce((sum, site) => sum + (results.sections[site]?.posts.length || 0), 0)
    return `${count} booru posts loaded`
  })

  // Only boorus are searched here: said on the page, with the way back to the own posts.
  const onlyBoorus = computed(() => (!remoteActive.value || libraryShown.value
    ? '' : store.remoteSites.map((id) => siteById(id)?.label || id).join(', ')))

  function showOwnPosts() {
    if (store.libraryKept) router.push({ path: '/' })
    else store.toggle(LIBRARY_SOURCE)
  }

  onUnmounted(() => {
    disposed = true
    results.dispose()
    store.leaveAddress()
  })

  // One reactive object for the template and the remote components.
  return reactive({
    results,
    enabled,
    remoteActive,
    libraryShown,
    onlyBoorus,
    showOwnPosts,
    layout,
    sections: results.sections,
    order: results.order,
    feed,
    anyLoading: results.anyLoading,
    entries,
    resultCountLabel,
    inLibraryPostId,
    libraryThumbUrl,
    sharedPostId,
    goToPage: (site, page) => results.goToPage(site, page),
    retry: (site) => results.retry(site),
    postByKey: (key) => results.postByKey(key),
    markImported: (key, postId, shared) => results.markImported(key, postId, shared),
    importedPosts,
    libraryPostById,
    rememberLibraryPost,
    updateLibraryPost,
    copiesOf,
    updateTags,
    openPost,
    start,
  })
}
