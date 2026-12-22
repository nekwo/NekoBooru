import { openingPageUrl, postUrl, startEarlyRequest } from '../posts'

// Opening the app at an address: its screen's code and first request start
// right away, next to the sign-in check instead of after it. The server answers
// 401 to that request when nobody is signed in; the router then opens the
// sign-in page as always.
export function startOpeningRoute(router) {
  const route = router.resolve(window.location.pathname + window.location.search)
  if (route.name === 'home') startEarlyRequest(openingPageUrl(route.query))
  if (route.name === 'post') startEarlyRequest(postUrl(route.params.id))
  loadScreen(route)
}

// While the grid or a post is on screen, the other one's code is fetched in a
// quiet moment, so opening a post or closing it never waits for code.
const OFTEN_NEXT = { home: { name: 'post', params: { id: 1 } }, post: { name: 'home' } }

export function loadNextScreenWhenIdle(router) {
  const whenIdle = window.requestIdleCallback || ((run) => setTimeout(run, 1000))
  router.afterEach((to, from, failure) => {
    const next = OFTEN_NEXT[to.name]
    if (next && !failure) whenIdle(() => loadScreen(router.resolve(next)))
  })
}

function loadScreen(route) {
  for (const { components } of route.matched) {
    // The router swaps the loader for the component once the screen has been open.
    const load = components?.default
    if (typeof load === 'function') load().catch(() => {}) // The navigation itself reports it.
  }
}
