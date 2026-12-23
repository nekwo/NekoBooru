// The list of boorus this server recommends: who asked to be on it, and what the
// admins decided.
import { computed, ref } from 'vue'
import { useAdminNoticesStore } from '../account'
import { publishingApi } from '../api'

export function useSettingsBooruList() {
  const notices = useAdminNoticesStore()
  const state = ref('loading') // 'loading', 'ready' or 'failed'
  const entries = ref([])
  const busy = ref(false)
  const status = ref(null)

  const inState = (...states) => entries.value.filter((entry) => states.includes(entry.state))
  const asked = computed(() => inState('asked'))
  const listed = computed(() => inState('listed'))
  const turnedDown = computed(() => inState('refused', 'removed'))

  async function load() {
    try {
      entries.value = await publishingApi.getListEntries()
      notices.waitingBoorus = asked.value.length
      state.value = 'ready'
    } catch {
      state.value = 'failed'
    }
  }

  async function decide(entry, wanted, adult) {
    busy.value = true
    status.value = null
    try {
      await publishingApi.decideOnEntry(entry.id, wanted, adult)
      await load()
    } catch (error) {
      status.value = { show: true, success: false, message: `This was not saved: ${error.message}` }
    } finally {
      busy.value = false
    }
  }

  return { state, asked, listed, turnedDown, busy, status, load, decide }
}
