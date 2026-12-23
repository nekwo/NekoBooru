// Telling the admins about a post somebody shares with you.
import { computed, ref, watch } from 'vue'
import { api } from '../api'
import { signInError, useAuthStore } from '../account'
import { mayEdit } from '../posts'

export function usePostReport({ post }) {
  const authStore = useAuthStore()
  const reporting = ref(false) // The dialog is open.
  const reason = ref('')
  const sending = ref(false)
  const reportError = ref('')
  const reported = ref(null) // The id of the post last reported from here.
  // Whoever may change a post needs nobody else to act on it.
  const canReport = computed(() => authStore.forOthers && Boolean(post.value?.sharedBy) && !mayEdit(post.value))
  const justReported = computed(() => reported.value !== null && reported.value === post.value?.id)
  watch(() => post.value?.id, closeReport)

  function openReport() {
    reason.value = ''
    reportError.value = ''
    reporting.value = true
  }

  function closeReport() {
    reporting.value = false
  }

  async function sendReport() {
    const text = reason.value.trim()
    if (!text || sending.value) return
    const { id } = post.value
    sending.value = true
    reportError.value = ''
    try {
      await api.reportPost(id, text)
      reported.value = id
      if (post.value?.id === id) closeReport()
    } catch (error) {
      if (post.value?.id === id) reportError.value = signInError(error, 'The report could not be sent.')
    } finally {
      sending.value = false
    }
  }

  return { reporting, reason, sending, reportError, canReport, justReported, openReport, closeReport, sendReport }
}
