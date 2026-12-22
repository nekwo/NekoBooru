// What waits for an admin, wherever they are in the app.
import { defineStore } from 'pinia'
import { ref } from 'vue'
import { api } from '../api'

// Asked again while someone moves around the app, but not more often than this.
const REFRESH_AFTER_MS = 10 * 60 * 1000

export const useAdminNoticesStore = defineStore('adminNotices', () => {
  // null until the server has said; an older one never does.
  const openReports = ref(null)
  const disk = ref(null)
  let askedAt = 0

  // A notice that cannot be loaded is left as it was: the pages it leads to say what is wrong.
  async function refresh() {
    if (Date.now() - askedAt < REFRESH_AFTER_MS) return
    askedAt = Date.now()
    await Promise.allSettled([
      api.getReports().then((reports) => { openReports.value = reports.length }),
      api.getRuntimeStatus().then((status) => { disk.value = status.disk || null }),
    ])
  }

  return { openReports, disk, refresh }
})
