// The server's terms of use, as its admin writes them.
import { computed, onMounted, ref } from 'vue'
import api from '../api'
import { useAuthStore } from '../account'
import { useSavedCopy } from '../ui'
import { STARTING_TERMS, WHO_TO_ASK } from './startingTerms.js'

export function useSettingsTerms() {
  const authStore = useAuthStore()
  const terms = ref({ enabled: false, text: '' })
  const { dirty, markSaved } = useSavedCopy(() => terms.value)
  // loading, ready or failed: what was never read must not be saved over.
  const state = ref('loading')
  const saving = ref(false)
  const status = ref(null)

  // What the admin should still do before these terms make sense.
  const problem = computed(() => {
    if (terms.value.enabled && !terms.value.text.trim()) return 'Write the terms before you show them.'
    if (terms.value.text.includes(WHO_TO_ASK)) return `Replace “${WHO_TO_ASK}” near the end.`
    return ''
  })
  const canSave = computed(() => state.value === 'ready' && (!terms.value.enabled || !problem.value))

  function adopt({ enabled, text }) {
    terms.value = { enabled: enabled === true, text: text || '' }
    markSaved()
  }

  async function load() {
    state.value = 'loading'
    try {
      adopt(await api.getAdminTerms())
      state.value = 'ready'
    } catch {
      state.value = 'failed'
    }
  }

  function useStartingText() {
    terms.value.text = STARTING_TERMS
  }

  async function save() {
    saving.value = true
    status.value = null
    try {
      adopt(await api.updateAdminTerms(terms.value))
      status.value = { show: true, success: true, message: terms.value.enabled ? 'Saved. Everyone can read the terms now.' : 'Saved. The terms are not shown.' }
      authStore.fetchStatus().catch(() => {}) // Only for the links to them.
    } catch (error) {
      status.value = { show: true, success: false, message: `Could not save the terms: ${error.message}` }
    } finally {
      saving.value = false
    }
  }

  onMounted(load)

  return { terms, dirty, state, saving, status, problem, canSave, load, useStartingText, save }
}
