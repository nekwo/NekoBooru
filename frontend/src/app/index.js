// The page around every screen, and the addresses that open them. Only main.js uses it.
// This is the package's door: other packages import from here only.
export { default as App } from './App.vue'
export { loadNextScreenWhenIdle, startOpeningRoute } from './openingRoute.js'
export { default as router } from './router.js'
