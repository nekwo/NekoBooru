// Whether people can make their own account, the codes for it, and what a new account starts with.
import { onMounted, ref } from 'vue'
import { api } from '../api'

export function useAdminSignUp() {
  const mode = ref('off')
  // { storageLimit: bytes or null, permissions: { [key of USER_TICKS]: boolean } }
  const newAccounts = ref(null)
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
      adopt(signUp)
      codes.value = made
      state.value = 'ready'
    } catch {
      state.value = 'failed'
    }
  }

  function adopt(signUp) {
    mode.value = signUp.mode
    newAccounts.value = signUp.newAccounts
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

  // `storageLimit`: the one new accounts get from now on, when it is set with the mode.
  function setMode(next, storageLimit) {
    return attempt(async () => {
      adopt(await api.updateSignUp({ mode: next, ...(storageLimit !== undefined && { newAccounts: { storageLimit } }) }))
    })
  }

  // Throws what the server refused.
  async function changeNewAccounts(patch) {
    adopt(await api.updateSignUp({ newAccounts: patch }))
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

  return { mode, newAccounts, codes, state, busy, error, fresh, load, setMode, changeNewAccounts, makeCode, withdraw }
}
