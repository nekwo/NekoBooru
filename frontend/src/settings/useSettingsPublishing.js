// The admin's switch: whether accounts here may publish at all.
import { ref } from 'vue'
import { publishingApi } from '../api'
import { useAuthStore } from '../account'

export function useSettingsPublishing() {
  const auth = useAuthStore()
  const state = ref('loading') // 'loading', 'ready' or 'failed'
  const enabled = ref(false)
  const saving = ref(false)
  const status = ref(null)

  async function load() {
    state.value = 'loading'
    try {
      enabled.value = (await publishingApi.getSwitch()).enabled === true
      state.value = 'ready'
    } catch {
      state.value = 'failed'
    }
  }

  // Resolves to what holds now, for the checkbox to show.
  async function set(wanted) {
    if (saving.value) return enabled.value
    if (!wanted && !window.confirm('Close every public booru on this server? Their addresses stop working at once. Their settings are kept.')) return true
    saving.value = true
    status.value = null
    try {
      enabled.value = (await publishingApi.setSwitch(wanted)).enabled === true
      status.value = { show: true, success: true, message: enabled.value ? 'Accounts may publish now.' : 'Every public booru here is closed.' }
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
