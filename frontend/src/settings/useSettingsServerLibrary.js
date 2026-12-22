// The library everyone on the server sees: which account's it is, and what goes there.
import { computed, reactive, ref, watch } from 'vue'
import { api } from '../api'
import { useAuthStore } from '../account'
import { useSavedCopy } from '../ui'

export function useSettingsServerLibrary() {
  const auth = useAuthStore()
  const state = ref('loading') // 'loading', 'ready' or 'failed'
  const names = ref([]) // The accounts that can be chosen.
  const choice = reactive({ name: null, everyoneShares: false, removeMetadata: true })
  const savedName = ref(null)
  const { dirty, markSaved } = useSavedCopy(() => choice)
  const saving = ref(false)
  const status = ref(null)

  // What becomes visible with a newly chosen account: { state, posts }.
  const preview = ref(null)
  const previewed = computed(() => !preview.value || preview.value.state === 'ready')
  const canSave = computed(() => state.value === 'ready' && previewed.value)

  function adopt(answer) {
    choice.name = answer?.name || null
    choice.everyoneShares = answer?.everyoneShares === true
    choice.removeMetadata = answer?.removeMetadata !== false
    savedName.value = choice.name
    preview.value = null
    markSaved()
  }

  async function load() {
    state.value = 'loading'
    try {
      const [answer, users] = await Promise.all([api.getServerLibrary(), api.getUsers()])
      names.value = users.filter((user) => user.isActive !== false).map((user) => user.username)
      adopt(answer)
      state.value = 'ready'
    } catch {
      state.value = 'failed'
    }
  }

  async function loadPreview() {
    const name = choice.name
    if (!name || name === savedName.value) {
      preview.value = null
      return
    }
    preview.value = { state: 'loading' }
    let found
    try {
      found = { state: 'ready', posts: (await api.previewServerLibrary(name)).posts }
    } catch {
      found = { state: 'failed' }
    }
    if (choice.name === name) preview.value = found
  }

  watch(() => choice.name, (name) => {
    if (!name) choice.everyoneShares = false // There is nowhere to share to.
    if (state.value === 'ready') loadPreview()
  })

  async function save() {
    if (!canSave.value || saving.value) return
    saving.value = true
    status.value = null
    try {
      adopt(await api.updateServerLibrary({ ...choice }))
      status.value = { show: true, success: true, message: choice.name ? `Saved. Everyone sees ${choice.name}'s library.` : 'Saved. There is no server library.' }
      refreshOwnAccount()
    } catch (error) {
      status.value = { show: true, success: false, message: `Could not save: ${error.message}` }
    } finally {
      saving.value = false
    }
  }

  // Where this admin's own uploads may go follows from it.
  async function refreshOwnAccount() {
    try {
      const me = await api.getMe()
      if (auth.user && me) auth.user = me
    } catch {
      // The next page load asks again.
    }
  }

  return { state, names, choice, savedName, dirty, saving, status, preview, canSave, load, loadPreview, save }
}
