// One's own account: the space it uses, and leaving with or without the library.
import { computed, ref } from 'vue'
import { api } from '../api'
import { signInError, useAuthStore } from '../account'

// Why an account cannot go yet, and what to do about it.
const CANNOT_GO = {
  last_admin: 'You are the only admin here. Make another account an admin first, on the Users page.',
  is_server_library: 'Your library is the server library. Choose another one in Settings under Server first, or none.',
}

export function useSettingsOwnData({ onLeft }) {
  const auth = useAuthStore()
  const storage = ref(null) // { used, limit }
  const storageState = ref('loading') // 'loading', 'ready' or 'failed'
  const share = computed(() => (storage.value?.limit > 0 ? Math.min(100, Math.round((storage.value.used / storage.value.limit) * 100)) : 0))
  const full = computed(() => storage.value?.limit != null && storage.value.used >= storage.value.limit)

  async function loadStorage() {
    storageState.value = 'loading'
    try {
      storage.value = await api.getStorage()
      storageState.value = 'ready'
    } catch {
      storageState.value = 'failed'
    }
  }

  const leaving = ref(false) // The form to delete the account is open.
  const password = ref('')
  const deleting = ref(false)
  const deleteStatus = ref(null)

  function askToLeave(open) {
    leaving.value = open
    password.value = ''
    deleteStatus.value = null
  }

  async function deleteAccount() {
    if (!password.value || deleting.value) return
    deleting.value = true
    deleteStatus.value = null
    try {
      await api.deleteAccount(password.value)
      auth.clear()
      onLeft()
    } catch (error) {
      const message = CANNOT_GO[error?.detail?.code] || signInError(error, 'The account could not be deleted.')
      deleteStatus.value = { show: true, success: false, message }
    } finally {
      password.value = ''
      deleting.value = false
    }
  }

  return { storage, storageState, share, full, loadStorage, leaving, password, deleting, deleteStatus, askToLeave, deleteAccount }
}
