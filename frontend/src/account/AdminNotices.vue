<template>
  <aside v-if="showReports || notices.waitingBoorus > 0 || notices.disk?.warning" class="admin-notices" aria-label="For admins">
    <p v-if="showReports">
      {{ notices.openReports === 1 ? 'One reported post waits' : `${notices.openReports} reported posts wait` }} for an admin.
      <router-link to="/admin/reports">Look at {{ notices.openReports === 1 ? 'it' : 'them' }}</router-link>
    </p>
    <p v-if="notices.waitingBoorus > 0">
      {{ notices.waitingBoorus === 1 ? 'One booru waits' : `${notices.waitingBoorus} boorus wait` }} for a place on this server’s list.
      <router-link to="/settings#booru-list">Look at {{ notices.waitingBoorus === 1 ? 'it' : 'them' }}</router-link>
    </p>
    <p v-if="notices.disk?.warning">
      <strong>{{ notices.disk.warning }}</strong>
      {{ diskRoomText(notices.disk) }} {{ HOW_TO_MAKE_ROOM }}
      <router-link to="/admin/users">See who uses how much</router-link>
    </p>
  </aside>
</template>

<script setup>
import { computed, onMounted, watch } from 'vue'
import { useRoute } from 'vue-router'
import { useAdminNoticesStore } from './adminNotices.js'
import { HOW_TO_MAKE_ROOM, diskRoomText } from './diskRoom.js'

const notices = useAdminNoticesStore()
const route = useRoute()
const showReports = computed(() => notices.openReports > 0 && route.name !== 'admin-reports')

onMounted(notices.refresh)
watch(() => route.path, notices.refresh)
</script>

<style scoped>
.admin-notices {
  display: grid;
  gap: 0.4rem;
  padding: 0.6rem 1.5rem;
  border-bottom: 1px solid var(--border);
  background: color-mix(in srgb, var(--warning) 22%, var(--bg-primary));
  font-size: 0.9rem;
}

.admin-notices a {
  color: color-mix(in srgb, var(--accent) 60%, var(--text-primary));
  text-decoration: underline;
}

@media (max-width: 480px) {
  .admin-notices {
    padding: 0.6rem 0.75rem;
  }
}
</style>
