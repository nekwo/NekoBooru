// Changing your own password: asks for the old one, and ends every other
// sign-in and access token of the account.
import { computed, onMounted, ref } from 'vue'
import api from '../api'
import { signInError, useAuthStore } from '../account'

export function useSettingsPassword({ account }) {
  const authStore = useAuthStore()
  const currentPassword = ref('')
  const newPassword = ref('')
  const repeatedPassword = ref('')
  const changing = ref(false)
  const passwordStatus = ref(null)

  // What still keeps the new password from being accepted, once there is one.
  const newPasswordProblem = computed(() => {
    if (newPassword.value && newPassword.value.length < authStore.minPasswordLength) return `Use at least ${authStore.minPasswordLength} characters.`
    if (repeatedPassword.value && repeatedPassword.value !== newPassword.value) return 'The two new passwords are not the same.'
    return ''
  })
  const canChange = computed(() => Boolean(currentPassword.value && newPassword.value && repeatedPassword.value)
    && !newPasswordProblem.value && !changing.value)

  onMounted(() => {
    authStore.fetchStatus().catch(() => {}) // The server refuses a short password by itself.
  })

  async function changePassword() {
    if (!canChange.value) return
    changing.value = true
    passwordStatus.value = null
    try {
      await api.changePassword(currentPassword.value, newPassword.value)
      currentPassword.value = newPassword.value = repeatedPassword.value = ''
      passwordStatus.value = { show: true, success: true, message: 'Password changed. You are signed out everywhere else.' }
      account.loadApiTokens().catch(() => {})
    } catch (err) {
      passwordStatus.value = { show: true, success: false, message: signInError(err, 'The password could not be changed.') }
    } finally {
      changing.value = false
    }
  }

  return { currentPassword, newPassword, repeatedPassword, newPasswordProblem, canChange, changing, passwordStatus, changePassword }
}
