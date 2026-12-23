// The invites to one library: 'mine', or for admins 'server'.
import { ref } from 'vue'
import { publishingApi } from '../api'

export function useSettingsInvites(library) {
  const state = ref('loading') // 'loading', 'ready', 'failed' or 'no library'
  const invites = ref([])
  const busy = ref(false)
  const status = ref(null)
  // The one just made, with its link: the server tells it this once.
  const fresh = ref(null)

  async function load() {
    try {
      invites.value = (await publishingApi.getInvites(library)).invites
      state.value = 'ready'
    } catch (error) {
      state.value = error.detail?.code === 'no_server_library' ? 'no library' : 'failed'
    }
  }

  async function change(what, failed) {
    if (busy.value) return false
    busy.value = true
    status.value = null
    try {
      await what()
      await load()
      return true
    } catch (error) {
      status.value = { show: true, success: false, message: `${failed}: ${error.message}` }
      return false
    } finally {
      busy.value = false
    }
  }

  const make = (wanted) => change(async () => {
    fresh.value = null
    fresh.value = await publishingApi.makeInvite(library, wanted)
  }, 'Could not make an invite')

  function takeBack(invite) {
    const question = invite.redeemedAt
      ? `Take back the invite${named(invite)}? They see nothing of the library any more. What they imported stays with them.`
      : `Take back the invite${named(invite)}? Its link stops working.`
    if (!window.confirm(question)) return
    change(async () => {
      await publishingApi.takeBackInvite(invite.id)
      if (fresh.value?.id === invite.id) fresh.value = null
    }, 'Could not take it back')
  }

  return { state, invites, busy, status, fresh, load, make, takeBack }
}

const named = ({ label }) => (label ? ` for “${label}”` : '')
