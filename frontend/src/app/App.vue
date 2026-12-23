<template>
  <div id="app">
    <AppHeader v-if="!route.meta.public && !signedOut" :dark="isDarkMode" @toggle-theme="toggleDarkMode" />
    <BackendStatus v-if="!route.meta.public" />
    <ShareOffers v-if="!route.meta.public && authStore.isAuthenticated" :key="authStore.user.username" />
    <AdminNotices v-if="!route.meta.public && authStore.isAdmin" />
    <main class="app-main">
      <KeptRouterView />
    </main>
    <footer class="neko-footer" v-if="!route.meta.public">
      <span class="paw-trail">&#x1F43E; &#x1F43E; &#x1F43E;</span>
    </footer>
  </div>
</template>

<script setup>
import { computed } from 'vue'
import { useRoute } from 'vue-router'
import { AdminNotices, ShareOffers, useAuthStore } from '../account'
import AppHeader from './AppHeader.vue'
import BackendStatus from './BackendStatus.vue'
import KeptRouterView from './KeptRouterView.vue'
import { useTheme } from './useTheme.js'

const route = useRoute()
const authStore = useAuthStore()
// Known to be; the first page may still be opening then.
const signedOut = computed(() => authStore.resolved && !authStore.isAuthenticated)
const { isDarkMode, toggleDarkMode } = useTheme()
</script>

<style src="./base.css"></style>

<style>
/* Main content */
.app-main {
  flex: 1;
  padding: 1.5rem;
  max-width: 1600px;
  margin: 0 auto;
  width: 100%;
}

/* The post page's "wide frame" toggle lifts the width cap. */
.app-main:has(.post-view.wide-frame) {
  max-width: none;
}

/* Neko footer */
.neko-footer {
  text-align: center;
  padding: 1.5rem;
  color: var(--text-muted);
  opacity: 0.4;
  user-select: none;
}

.paw-trail {
  font-size: 1rem;
  letter-spacing: 0.5rem;
}

@media (max-width: 768px) {
  .app-main {
    padding: 1rem;
  }
}

@media (max-width: 480px) {
  .app-main {
    padding: 0.75rem;
  }
}
</style>
