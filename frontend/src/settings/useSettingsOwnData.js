// One's own account: the space it uses, and leaving with or without the library.
import { computed, ref } from 'vue'
import { api } from '../api'
import { signInError, useAuthStore } from '../account'
import { formatBytes } from '../ui'

// Why an account cannot go yet, and what to do about it.
const CANNOT_GO = {
  last_admin: 'You are the only admin here. Make another account an admin first, on the Users page.',
  is_server_library: 'Your library is the server library. Choose another one in Settings under Server first, or none.',
}

export function useSettingsOwnData({ onLeft }) {
  const auth = useAuthStore()
  const storage = ref(null) // { used, limit, deleted }
  const leftOver = ref(null) // { count, bytes }
  const storageState = ref('loading') // 'loading', 'ready' or 'failed'
  const share = computed(() => (storage.value?.limit > 0 ? Math.min(100, Math.round((storage.value.used / storage.value.limit) * 100)) : 0))
  const full = computed(() => storage.value?.limit != null && storage.value.used >= storage.value.limit)

  async function loadStorage() {
    storageState.value = 'loading'
    try {
      ;[storage.value, leftOver.value] = await Promise.all([api.getStorage(), api.getLeftOverUploads()])
      storageState.value = 'ready'
    } catch {
      storageState.value = 'failed'
    }
  }

  const removing = ref(false)
  const removeStatus = ref(null)

  async function removeDeleted() {
    const size = formatBytes(storage.value.deleted)
    if (!window.confirm(`Remove ${size} of deleted posts for good? They cannot be brought back, by nobody.`)) return
    removing.value = true
    removeStatus.value = null
    try {
      const { removed, bytes } = await api.removeDeletedPosts()
      removeStatus.value = { show: true, success: true, message: `Removed ${removed} deleted ${removed === 1 ? 'post' : 'posts'}. You have ${formatBytes(bytes)} back.` }
      storage.value = { ...storage.value, ...await api.getStorage() }
    } catch (error) {
      removeStatus.value = { show: true, success: false, message: `That did not work: ${error.message}` }
    } finally {
      removing.value = false
    }
  }

  const clearing = ref(false)
  const clearStatus = ref(null)

  async function deleteLeftOver() {
    const { count, bytes } = leftOver.value
    const files = `${count} ${count === 1 ? 'upload' : 'uploads'} (${formatBytes(bytes)})`
    if (!window.confirm(`Delete ${files} that ${count === 1 ? 'is' : 'are'} not a post? Files that wait on the upload page in another tab go too. Your posts stay.`)) return
    clearing.value = true
    clearStatus.value = null
    try {
      leftOver.value = await api.deleteLeftOverUploads()
      clearStatus.value = leftOver.value.count
        ? { show: true, success: false, message: 'Some could not be deleted because they are in use. Try again in a moment.' }
        : { show: true, success: true, message: `Deleted. You have ${formatBytes(bytes)} back.` }
    } catch (error) {
      clearStatus.value = { show: true, success: false, message: `That did not work: ${error.message}` }
    } finally {
      clearing.value = false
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

  return {
    storage, storageState, share, full, loadStorage, removing, removeStatus, removeDeleted,
    leftOver, clearing, clearStatus, deleteLeftOver,
    leaving, password, deleting, deleteStatus, askToLeave, deleteAccount,
  }
}
