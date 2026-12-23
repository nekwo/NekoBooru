// Which accounts share their library with which, as the server last told this account.
import { defineStore } from 'pinia'
import { computed, ref } from 'vue'
import { api } from '../api'
import { useAuthStore } from './auth.js'

// Asked again while someone moves around the app, but not more often than this.
const REFRESH_AFTER_MS = 10 * 60 * 1000

export const useSharesStore = defineStore('shares', () => {
  const auth = useAuthStore()
  const told = ref({ user: null, shares: {} })
  let asked = { user: null, at: 0 }

  // By name. Another account signed in since is told nothing of the last one's.
  const names = (list) => computed(() => (told.value.user === auth.user?.username && told.value.shares[list]) || [])

  async function adopt(request) {
    const user = auth.user?.username
    const shares = await request
    told.value = { user, shares }
    return shares
  }

  const load = () => adopt(api.getShares())
  const shareWith = (usernames) => adopt(api.setShares(usernames))

  // Accept what somebody offers, or decline it, or change either later.
  async function answer(name, declined) {
    await adopt(api.setShareDeclined(name, declined))
    await auth.askAgain() // the gallery and its choice of libraries follow
  }

  async function refresh() {
    const user = auth.user?.username
    if (asked.user === user && Date.now() - asked.at < REFRESH_AFTER_MS) return
    asked = { user, at: Date.now() }
    await load().catch(() => {}) // Asked again later; Settings says what is wrong.
  }

  return {
    sharedWithMe: names('sharedWithMe'),
    offeredToMe: names('offeredToMe'),
    waitingForOthers: names('waitingForOthers'),
    declinedByMe: names('declinedByMe'),
    declinedByOthers: names('declinedByOthers'),
    load,
    shareWith,
    answer,
    refresh,
  }
})
