// Where new posts go: your own library or the server library. Every way to add a
// post reads it here, and UploadLibraryChoice.vue shows it. The rule itself is
// shared with the browser extension (browser-extension/shared/server-library.js).
import { defineStore } from 'pinia'
import { computed, ref } from 'vue'
import '../../../browser-extension/shared/server-library.js'
import { api } from '../api'
import { useAuthStore } from '../account'

const { EVERYONE_SEES, LABELS, MINE, SERVER, placeFor, refusalText, rightsChanged } = globalThis.NekoBooruServerLibrary
export { EVERYONE_SEES, MINE, SERVER, refusalText, rightsChanged }

// The choice belongs to the browser, as the ticked boorus do.
const REMEMBERED = 'uploadLibrary'

export const useUploadLibraryStore = defineStore('uploadLibrary', () => {
  const auth = useAuthStore()
  const wanted = ref(localStorage.getItem(REMEMBERED) === SERVER ? SERVER : MINE)
  const place = computed(() => placeFor(auth.user, wanted.value))

  // There is a choice to show, or everything goes where everyone sees it.
  const offered = computed(() => place.value.offered)
  const isPublic = computed(() => place.value.public)
  // What to send along with a new post; undefined for a server too old to know.
  const library = computed(() => place.value.library)
  const choice = computed({
    get: () => (library.value === SERVER ? SERVER : MINE),
    set(value) {
      wanted.value = value === SERVER ? SERVER : MINE
      localStorage.setItem(REMEMBERED, wanted.value)
    },
  })
  // Whether your own posts can be moved over there.
  const canMoveThere = computed(() => {
    const server = auth.user?.serverLibrary
    return Boolean(server) && server.name !== auth.user.username && (server.mayAdd === true || server.mustAdd === true)
  })
  const choices = [MINE, SERVER].map((value) => ({ value, label: LABELS[value] }))

  // The server refused something this page still offered: ask what holds now.
  async function askAgain() {
    try {
      const me = await api.getMe()
      if (auth.user && me) auth.user = me
    } catch {
      // The next refusal, or a reload, asks again.
    }
  }
  window.addEventListener('neko:rights-changed', askAgain)

  return { offered, isPublic, library, choice, choices, canMoveThere }
})
