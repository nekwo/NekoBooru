<template>
  <div class="admin-view">
    <h1>Admin</h1>
    <nav class="admin-nav" aria-label="Admin pages">
      <router-link to="/admin/users">Users</router-link>
      <router-link to="/admin/blocked">Blocked files</router-link>
      <router-link to="/admin/log">What admins did</router-link>
    </nav>
    <router-view />
  </div>
</template>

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
</style>
