// A checkbox that turns something on or off for the whole server and saves at once.
//   read, write  ask the server and tell it; both resolve to what holds then
//   question     asked before it is turned off
//   done         what to say once it is on (true) or off (false)
import { ref } from 'vue'
import { useAuthStore } from '../account'

export function useServerSwitch({ read, write, question = '', done }) {
  const auth = useAuthStore()
  const state = ref('loading') // 'loading', 'ready' or 'failed'
  const enabled = ref(false)
  const saving = ref(false)
  const status = ref(null)

  async function load() {
    state.value = 'loading'
    try {
      enabled.value = await read()
      state.value = 'ready'
    } catch {
      state.value = 'failed'
    }
  }

  // Resolves to what holds now, for the checkbox to show.
  async function set(wanted) {
    if (saving.value) return enabled.value
    if (!wanted && question && !window.confirm(question)) return true
    saving.value = true
    status.value = null
    try {
      enabled.value = await write(wanted)
      status.value = { show: true, success: true, message: done(enabled.value) }
      // What accounts may do depends on it, this one's page included.
      await auth.askAgain()
    } catch (error) {
      status.value = { show: true, success: false, message: `Could not change this: ${error.message}` }
    } finally {
      saving.value = false
    }
    return enabled.value
  }

  return { state, enabled, saving, status, load, set }
}
