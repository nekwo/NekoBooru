// Account & Sharing: who this library is shared with, and API tokens.
import { ref } from 'vue'
import { useAuthStore } from '../account'
import api from '../api'
import { serverTime, useSavedCopy } from '../ui'

export function useSettingsAccount() {
  const authStore = useAuthStore()
  const accountState = ref('loading') // 'loading', 'ready' or 'failed'
  const directoryUsernames = ref([])
  const shareSelection = ref([])
  const sharedWithMe = ref([])
  const declinedByMe = ref([])
  const declinedByOthers = ref([])
  const declining = ref(false)
  const declineStatus = ref(null)
  const sharesSaving = ref(false)
  // Ticking and unticking reorders the list, so compare it sorted.
  const { dirty: sharesDirty, markSaved: markSharesSaved } = useSavedCopy(() => [...shareSelection.value].sort())
  const sharesStatus = ref(null)
  const tokenStatus = ref(null)
  const apiTokens = ref([])
  const newTokenLabel = ref('')
  const newRawToken = ref('')
  const tokenCreating = ref(false)

  async function loadAccountSharing() {
    try {
      const [directory, shares, tokens] = await Promise.all([
        api.getDirectory(),
        api.getShares(),
        api.getApiTokens(),
      ])
      directoryUsernames.value = directory
      shareSelection.value = shares.sharedByMe
      markSharesSaved()
      showOthers(shares)
      apiTokens.value = tokens
      accountState.value = 'ready'
    } catch (err) {
      // Settings page still works even if this section's fetch fails.
      console.error('Failed to load account/sharing settings', err)
      accountState.value = 'failed'
    }
  }

  function showOthers(shares) {
    sharedWithMe.value = shares.sharedWithMe
    declinedByMe.value = shares.declinedByMe
    declinedByOthers.value = shares.declinedByOthers
  }

  async function setDeclined(name, declined) {
    declining.value = true
    declineStatus.value = null
    try {
      showOthers(await api.setShareDeclined(name, declined))
      await authStore.askAgain() // the gallery's choice of libraries follows
    } catch (err) {
      declineStatus.value = failed('Could not change this', err)
    } finally {
      declining.value = false
    }
  }

  async function saveShares() {
    sharesSaving.value = true
    sharesStatus.value = null
    try {
      showOthers(await api.setShares(shareSelection.value))
      markSharesSaved()
      sharesStatus.value = { show: true, success: true, message: 'Sharing saved.' }
    } catch (err) {
      sharesStatus.value = failed('Could not save sharing', err)
    } finally {
      sharesSaving.value = false
    }
  }

  async function loadApiTokens() {
    apiTokens.value = await api.getApiTokens()
  }

  async function createToken() {
    if (!newTokenLabel.value.trim()) return
    tokenCreating.value = true
    tokenStatus.value = null
    try {
      const created = await api.createApiToken(newTokenLabel.value.trim())
      newRawToken.value = created.token
      newTokenLabel.value = ''
      await loadApiTokens()
    } catch (err) {
      tokenStatus.value = failed('Could not create the token', err)
    } finally {
      tokenCreating.value = false
    }
  }

  async function revokeToken(token) {
    if (!window.confirm(`Revoke "${token.label}"? Whatever uses this token is signed out and needs a new one.`)) return
    tokenStatus.value = null
    try {
      await api.deleteApiToken(token.id)
      await loadApiTokens()
      tokenStatus.value = { show: true, success: true, message: `"${token.label}" revoked.` }
    } catch (err) {
      tokenStatus.value = failed('Could not revoke the token', err)
    }
  }

  function failed(what, err) {
    return { show: true, success: false, message: `${what}: ${err.message || 'request failed'}` }
  }

  function formatDate(value) {
    if (!value) return ''
    return serverTime(value).toLocaleDateString()
  }
  return {
    accountState,
    directoryUsernames,
    shareSelection,
    sharedWithMe,
    declinedByMe,
    declinedByOthers,
    declining,
    declineStatus,
    setDeclined,
    sharesSaving,
    sharesDirty,
    sharesStatus,
    tokenStatus,
    apiTokens,
    newTokenLabel,
    newRawToken,
    tokenCreating,
    loadAccountSharing,
    loadApiTokens,
    saveShares,
    createToken,
    revokeToken,
    formatDate,
  }
}
