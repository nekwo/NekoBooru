import { ref } from 'vue'

// The home view stays alive (KeptRouterView's KeepAlive) while the user is on
// a post opened from it, so Back shows the grid at once, as it was left: page,
// scroll, booru pages, selection and running Import-card queue. HomeView brings
// itself up to date as it comes back. It is dropped (its results disposed, its
// queue cancelled) on any route that is not a post, logout included.
export const keepHome = ref(false)

const KEPT_THROUGH = new Set(['home', 'booru-post', 'post'])

export function installHomeKeepAlive(router) {
  router.afterEach((to, from, failure) => {
    if (failure) return
    // KeepAlive caches only what `include` matched while it was shown, so
    // home is cacheable whenever it is open and dropped as it is left for
    // anything but a post. Coming from elsewhere to a post keeps nothing.
    if (to.name === 'home') keepHome.value = true
    else if (!KEPT_THROUGH.has(to.name)) keepHome.value = false
  })
}
