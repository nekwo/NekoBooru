// Everyone who has an account here, and what an admin does with them.
import { ref } from 'vue'
import { api } from '../api'
import { useAuthStore } from './auth.js'

export function useAdminUsers() {
  const auth = useAuthStore()
  const users = ref([])
  // loading, ready or failed
  const state = ref('loading')

  async function load() {
    try {
      users.value = await api.getUsers()
      state.value = 'ready'
    } catch {
      // A list that is there already stays.
      if (state.value !== 'ready') state.value = 'failed'
    }
  }

  function tryAgain() {
    state.value = 'loading'
    return load()
  }

  // An answer may leave out what only the list has, such as the room used.
  async function change(user, patch) {
    Object.assign(user, await api.updateUser(user.id, patch))
  }

  async function create(user) {
    await api.createUser(user)
    // With a second account the server counts as used by other people.
    await Promise.all([load(), auth.askAgain()])
  }

  async function remove(user) {
    await api.deleteUser(user.id)
    users.value = users.value.filter(({ id }) => id !== user.id)
  }

  return { users, state, load, tryAgain, change, create, remove }
}
