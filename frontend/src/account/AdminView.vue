<template>
  <div class="admin-view">
    <h1>Admin</h1>
    <nav class="admin-nav" aria-label="Admin pages">
      <router-link to="/admin/users">Users</router-link>
      <router-link v-if="authStore.forOthers" to="/admin/reports">Reports<span v-if="notices.openReports" class="count">{{ notices.openReports }}</span></router-link>
      <router-link v-if="authStore.forOthers" to="/admin/blocked">Blocked files</router-link>
      <router-link to="/admin/log">What admins did</router-link>
    </nav>
    <router-view />
  </div>
</template>

<script setup>
import { useAdminNoticesStore } from './adminNotices.js'
import { useAuthStore } from './auth.js'

const authStore = useAuthStore()
const notices = useAdminNoticesStore()
</script>

<style scoped>
.admin-view {
  max-width: 60rem;
  margin: 0 auto;
}

.admin-nav {
  display: flex;
  flex-wrap: wrap;
  gap: 0.25rem;
  margin: 1rem 0 1.5rem;
  border-bottom: 1px solid var(--border);
}

.admin-nav a {
  padding: 0.5rem 0.9rem;
  border-bottom: 2px solid transparent;
  color: var(--text-secondary);
  font-weight: 500;
}

.admin-nav a:hover {
  color: var(--text-primary);
}

.admin-nav a.router-link-active {
  border-bottom-color: var(--accent);
  color: var(--text-primary);
}

.count {
  margin-left: 0.4rem;
  padding: 0.05rem 0.5rem;
  border-radius: 1rem;
  background: var(--coral-soft);
  color: var(--text-primary);
  font-size: 0.8rem;
}

@media (max-width: 600px) {
  .admin-nav {
    justify-content: space-between;
    gap: 0;
  }

  .admin-nav a {
    padding: 0.5rem 0.25rem;
    font-size: 0.85rem;
  }
}
</style>
