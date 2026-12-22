// Whether people can make their own account, and the codes for it.
import { onMounted, ref } from 'vue'
import { api } from '../api'

export function useAdminSignUp() {
  const mode = ref('off')
  const codes = ref([])
  // loading, ready or failed
  const state = ref('loading')
  const busy = ref(false)
  const error = ref('')
  // The code just made, which the server tells only once: { label, code }.
  const fresh = ref(null)

  async function load() {
    state.value = 'loading'
    try {
      const [signUp, made] = await Promise.all([api.getSignUp(), api.getSignUpCodes()])
      mode.value = signUp.mode
      codes.value = made
      state.value = 'ready'
    } catch {
      state.value = 'failed'
    }
  }

  // Whether it worked; if not, `error` says why.
  async function attempt(work) {
    busy.value = true
    error.value = ''
    try {
      await work()
      return true
    } catch (err) {
      error.value = err.message || 'That did not work.'
      return false
    } finally {
      busy.value = false
    }
  }

  function setMode(next) {
    return attempt(async () => { mode.value = (await api.updateSignUp(next)).mode })
  }

  function makeCode({ label, uses, days }) {
    return attempt(async () => {
      const { code, ...made } = await api.createSignUpCode({ label, uses, days })
      codes.value = [made, ...codes.value]
      fresh.value = { label: made.label, code }
    })
  }

  function withdraw({ id }) {
    return attempt(async () => {
      await api.deleteSignUpCode(id)
      codes.value = codes.value.filter((code) => code.id !== id)
    })
  }

  onMounted(load)

  return { mode, codes, state, busy, error, fresh, load, setMode, makeCode, withdraw }
}
