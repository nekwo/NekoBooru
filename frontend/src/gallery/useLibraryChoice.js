// Whose posts the home search shows: everyone's you may see, your own, the server
// library's, or those of one person who shares with you. The choice lives in the address, like the
// rest of the search; usePostBrowser follows it.
import { computed } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { useAuthStore } from '../account'
import { MY_LIBRARY, libraryOf, usePostsStore } from '../posts'

export function useLibraryChoice() {
  const auth = useAuthStore()
  const postsStore = usePostsStore()
  const route = useRoute()
  const router = useRouter()

  // The library everyone here sees; not a choice of its own for the account it belongs to.
  const serverName = computed(() => {
    const name = auth.user?.serverLibrary?.name
    return name && name !== auth.user.username ? name : ''
  })
  const people = computed(() => (auth.user?.sharedWithMe || []).filter((name) => name !== serverName.value))
  const libraryChoices = computed(() => {
    const choices = [
      { value: '', label: 'All libraries' },
      { value: MY_LIBRARY, label: 'My library' },
      ...(serverName.value ? [{ value: libraryOf(serverName.value), label: 'Server library' }] : []),
      ...people.value.map((name) => ({ value: libraryOf(name), label: `${name}'s library` })),
    ]
    // An old link can name someone who no longer shares: say so, and let them out.
    const current = postsStore.library
    if (!choices.some(({ value }) => value === current)) {
      choices.push({ value: current, label: `${current.slice(libraryOf('').length)}'s library (not shared)` })
    }
    return choices
  })
  const libraryChoiceOffered = computed(() => libraryChoices.value.length > 2)

  const libraryChoice = computed({
    get: () => postsStore.library,
    set: (library) => router.push({ query: { ...route.query, page: undefined, library: library || undefined } }),
  })

  return { libraryChoice, libraryChoices, libraryChoiceOffered }
}
