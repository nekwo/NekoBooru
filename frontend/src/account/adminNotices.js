// What waits for an admin, wherever they are in the app.
import { defineStore } from 'pinia'
import { ref } from 'vue'
import { api } from '../api'

export const useAdminNoticesStore = defineStore('adminNotices', () => {
  // null until the server has said; an older one never does.
  const openReports = ref(null)

  async function countReports() {
    openReports.value = (await api.getReports()).length
  }

  return { openReports, countReports }
})
