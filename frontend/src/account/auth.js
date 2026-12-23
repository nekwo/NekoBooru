import { defineStore } from 'pinia'
import { ref, computed } from 'vue'
import { api } from '../api'

export const useAuthStore = defineStore('auth', () => {
  const user = ref(null)
  const hasUsers = ref(true)
  // The first account on a server others can reach needs the code it wrote to its log.
  const setupCodeNeeded = ref(false)
  // Who may make their own account: nobody ('off'), who has a code from the admin ('code'), anyone ('open').
  const signUpMode = ref('off')
  // Whether this server's admin wrote terms; null until fetchStatus() has asked.
  const hasTerms = ref(null)
  // The server's rule wherever a password is set, asked for with fetchStatus().
  const minPasswordLength = ref(8)
  // Tracks whether fetchMe() has resolved at least once, so the router guard
  // can wait for it instead of redirecting to /login on the first render.
  const resolved = ref(false)

  const isAuthenticated = computed(() => user.value !== null)
  const isAdmin = computed(() => Boolean(user.value?.isAdmin))
  // Booru search capability from /api/auth/me; the only thing the UI reads
  // to decide whether the source picker and remote results exist at all.
  const canBrowseBoorus = computed(() => user.value?.canBrowseBoorus === true)

  // Whoever runs the server updates it from outside (a container): what would
  // change its program or its folders is refused, and not offered.
  const managed = computed(() => user.value?.managed === true)

  // Whether what is only for hosting other people is there at all. An older server does not say, and has it.
  const forOthers = computed(() => user.value?.forOthers !== false)

  // An admin looks after the server library's tags and pools, too; to the account
  // it belongs to they are simply its own.
  const managesServerLibrary = computed(() => {
    const name = user.value?.serverLibrary?.name
    return isAdmin.value && Boolean(name) && name !== user.value.username
  })

  async function fetchStatus() {
    const status = await api.getAuthStatus()
    hasUsers.value = status.hasUsers
    setupCodeNeeded.value = status.setupCodeNeeded === true
    signUpMode.value = ['code', 'open'].includes(status.signUp) ? status.signUp : 'off'
    hasTerms.value = status.hasTerms === true
    if (status.minPasswordLength > 0) minPasswordLength.value = status.minPasswordLength
    return status
  }

  async function fetchMe() {
    try {
      user.value = await api.getMe()
    } catch {
      user.value = null
    } finally {
      resolved.value = true
    }
    return user.value
  }

  // What this account may do has changed: ask what holds now. Without an answer
  // the page keeps what it knows; the next refusal, or a reload, asks again.
  async function askAgain() {
    const me = await api.getMe().catch(() => null)
    if (user.value && me) user.value = me
  }

  // Who is signed in, asked once however many wait for it at start-up (main.js
  // and the router's first navigation). Only the sign-in page needs to know
  // whether any account exists, so a signed-in user does not wait for that.
  let starting = null
  function init() {
    starting ||= (async () => {
      try {
        if (!await fetchMe()) await fetchStatus()
      } catch (error) {
        // No answer from the server: the next navigation asks again.
        resolved.value = false
        starting = null
        throw error
      }
    })()
    return starting
  }

  // The login answers carry the bare user; /me adds the capabilities
  // (canBrowseBoorus, shares). Keep the bare user if /me is unreachable.
  async function adoptSignedInUser(signedIn) {
    user.value = signedIn
    hasUsers.value = true
    try {
      user.value = (await api.getMe()) || signedIn
    } catch {
      // Capabilities stay off until the next fetchMe().
    }
    return user.value
  }

  async function login(username, password) {
    return adoptSignedInUser(await api.login(username, password))
  }

  async function bootstrapAdmin(username, password, setupCode) {
    return adoptSignedInUser(await api.bootstrapAdmin(username, password, setupCode))
  }

  async function signUp(username, password, code) {
    return adoptSignedInUser(await api.signUp(username, password, code))
  }

  async function logout() {
    try {
      await api.logout()
    } finally {
      user.value = null
    }
  }

  function clear() {
    user.value = null
  }

  return {
    user,
    hasUsers,
    setupCodeNeeded,
    signUpMode,
    hasTerms,
    minPasswordLength,
    resolved,
    isAuthenticated,
    isAdmin,
    canBrowseBoorus,
    managed,
    forOthers,
    managesServerLibrary,
    fetchStatus,
    fetchMe,
    askAgain,
    init,
    login,
    bootstrapAdmin,
    signUp,
    logout,
    clear,
  }
})
