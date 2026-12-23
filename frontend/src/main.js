import { createApp } from 'vue'
import { createPinia } from 'pinia'
import { App, loadNextScreenWhenIdle, router, startOpeningRoute } from './app'
import { useAuthStore } from './account'
import { mirrorSourcesInto } from './boorus'

startOpeningRoute(router)
loadNextScreenWhenIdle(router)

const app = createApp(App)

app.use(createPinia())
app.use(router)
mirrorSourcesInto(router)

const authStore = useAuthStore()

window.addEventListener('neko:unauthorized', () => {
  authStore.clear()
  if (!router.currentRoute.value.meta.public) {
    router.push({ name: 'login', query: { redirect: router.currentRoute.value.fullPath } })
  }
})

// Resolve auth state before the router's first navigation, so the
// beforeEach guard already knows whether to allow it through. A page for
// anyone does not ask who is there; it only waits for its own code, so that the
// header of the signed-in app never shows around it.
const { forAnyone } = router.resolve(window.location.pathname).meta
const ready = forAnyone ? router.isReady() : authStore.init()
ready.finally(() => app.mount('#app'))
