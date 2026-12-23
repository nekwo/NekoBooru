// What waits for an admin, wherever they are in the app.
import { defineStore } from 'pinia'
import { ref } from 'vue'
import { api } from '../api'

// Asked again while someone moves around the app, but not more often than this.
const REFRESH_AFTER_MS = 10 * 60 * 1000

export const useAdminNoticesStore = defineStore('adminNotices', () => {
  // null until the server has said; an older one never does.
  const openReports = ref(null)
  const waitingBoorus = ref(null)
  const disk = ref(null)
  let askedAt = 0

  // A notice that cannot be loaded is left as it was: the pages it leads to say what is wrong.
  async function refresh() {
    if (Date.now() - askedAt < REFRESH_AFTER_MS) return
    askedAt = Date.now()
    try {
      const waiting = await api.getAdminNotices()
      openReports.value = waiting.openReports
      waitingBoorus.value = waiting.waitingBoorus
      disk.value = waiting.disk
    } catch {
      // Asked again with the next page.
    }
  }

  return { openReports, waitingBoorus, disk, refresh }
})
