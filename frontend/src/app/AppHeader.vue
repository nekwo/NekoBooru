<template>
  <header class="app-header">
    <div class="header-left">
      <router-link to="/" class="logo">
        <span class="logo-ears" aria-hidden="true"></span>
        <span class="logo-neko">Neko</span><span class="logo-booru">Booru</span>
      </router-link>
      <nav class="main-nav desktop-nav">
        <router-link v-for="link in links" :key="link.to" :to="link.to" v-bind="highlight(link)">{{ link.label }}</router-link>
      </nav>
    </div>
    <div class="header-right">
      <SearchBar />
      <SourcePicker v-if="route.name === 'home'" />
      <span v-if="authStore.user" class="current-user">{{ authStore.user.username }}</span>
      <button v-if="authStore.isAuthenticated" class="btn btn-secondary btn-sm header-logout" @click="handleLogout">Log out</button>
      <button class="theme-toggle desktop-theme-toggle" @click="$emit('toggle-theme')" :title="dark ? 'Light mode' : 'Dark mode'">
        {{ dark ? '&#9788;' : '&#9789;' }}
      </button>
      <button class="hamburger-btn" @click="toggleMobileMenu" :class="{ active: mobileMenuOpen }">
        <span></span>
        <span></span>
        <span></span>
      </button>
    </div>
  </header>

  <!-- Mobile Menu Overlay -->
  <div class="mobile-menu-overlay" :class="{ open: mobileMenuOpen }" @click="closeMobileMenu">
    <nav class="mobile-menu" @click.stop>
      <p v-if="authStore.user" class="mobile-menu-user">Signed in as <strong>{{ authStore.user.username }}</strong></p>
      <router-link v-for="link in links" :key="link.to" :to="link.to" v-bind="highlight(link)" @click="closeMobileMenu">{{ link.label }}</router-link>
      <button v-if="authStore.isAuthenticated" class="mobile-theme-toggle" @click="handleLogout">Log out</button>
      <button class="mobile-theme-toggle" @click="$emit('toggle-theme')">
        {{ dark ? '&#9788; Light Mode' : '&#9789; Dark Mode' }}
      </button>
    </nav>
  </div>
</template>

<script setup>
import { computed, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { useAuthStore } from '../account'
import { LIBRARY_SOURCE, SourcePicker } from '../boorus'
import SearchBar from './SearchBar.vue'

defineProps({
  dark: { type: Boolean, required: true },
})
defineEmits(['toggle-theme'])

const mobileMenuOpen = ref(false)
const route = useRoute()
const router = useRouter()
const authStore = useAuthStore()

// The library alone: a booru knows nothing of them and would show all it has.
const FAVORITES = `/?q=fav:true&sources=${LIBRARY_SOURCE}`

const links = computed(() => [
  { to: '/', label: 'Posts' },
  { to: FAVORITES, label: 'Favorites' },
  ...(authStore.canBrowseBoorus ? [{ to: '/explore', label: 'Boorus' }] : []),
  { to: '/tags', label: 'Tags' },
  { to: '/pools', label: 'Pools' },
  { to: '/upload', label: 'Upload' },
  { to: '/stats', label: 'Stats' },
  { to: '/settings', label: 'Settings' },
  ...(authStore.isAdmin ? [{ to: '/admin', label: 'Admin' }] : []),
])

// Posts and Favorites are one page to the router, which leaves the search out: only one of them is lit.
function highlight({ to }) {
  if (route.path !== '/' || (to !== '/' && to !== FAVORITES)) return {}
  const current = to === (route.query.q === 'fav:true' ? FAVORITES : '/')
  return { activeClass: current ? 'router-link-active' : '', ariaCurrentValue: current ? 'page' : 'false' }
}

async function handleLogout() {
  await authStore.logout()
  router.push({ name: 'login' })
}

// Close mobile menu on route change
watch(() => route.path, closeMobileMenu)

function toggleMobileMenu() {
  mobileMenuOpen.value = !mobileMenuOpen.value
}

function closeMobileMenu() {
  mobileMenuOpen.value = false
}
</script>

<style>
/* Header */
.app-header {
  background: var(--bg-primary);
  border-bottom: 1px solid var(--border);
  padding: 0 1.5rem;
  height: 60px;
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 1rem;
  position: sticky;
  top: 0;
  z-index: 100;
}

.header-left {
  display: flex;
  align-items: center;
  gap: 2.5rem;
}

.logo {
  font-size: 1.35rem;
  font-weight: 700;
  display: flex;
  align-items: center;
  gap: 0;
}

.logo:hover {
  text-decoration: none;
}

.logo-neko {
  color: var(--coral);
}

.logo-booru {
  color: var(--text-primary);
}

/* Cat ears on logo */
.logo-ears {
  position: relative;
  display: inline-block;
  width: 22px;
  height: 14px;
  margin-right: 2px;
  flex-shrink: 0;
}

.logo-ears::before,
.logo-ears::after {
  content: '';
  position: absolute;
  bottom: 0;
  width: 10px;
  height: 14px;
  background: var(--coral);
  border-radius: 2px 2px 0 0;
  clip-path: polygon(50% 0%, 0% 100%, 100% 100%);
}

.logo-ears::before {
  left: 0;
  transform: rotate(-8deg);
}

.logo-ears::after {
  right: 0;
  transform: rotate(8deg);
}

.main-nav {
  display: flex;
  gap: 0.25rem;
}

.main-nav a {
  color: var(--text-secondary);
  font-weight: 500;
  padding: 0.5rem 1rem;
  border-radius: 0.5rem;
  transition: all 0.2s;
}

.main-nav a:hover {
  color: var(--text-primary);
  background: var(--bg-tertiary);
}

.main-nav a.router-link-active {
  color: var(--accent);
  background: var(--accent-soft);
}

.header-right {
  display: flex;
  align-items: center;
  gap: 0.75rem;
}

.current-user {
  color: var(--text-secondary);
  font-size: 0.9rem;
  white-space: nowrap;
}

.header-logout {
  white-space: nowrap;
  flex-shrink: 0;
}

.mobile-menu-user {
  padding: 0.5rem 1rem 0.75rem;
  color: var(--text-muted);
  font-size: 0.85rem;
  overflow-wrap: anywhere;
}

.mobile-menu-user strong {
  color: var(--text-secondary);
}

.theme-toggle {
  background: var(--bg-tertiary);
  border: 1px solid var(--border);
  border-radius: 0.5rem;
  width: 38px;
  height: 38px;
  font-size: 1.1rem;
  color: var(--text-secondary);
  display: flex;
  align-items: center;
  justify-content: center;
}

.theme-toggle:hover {
  background: var(--accent-soft);
  border-color: var(--accent);
  color: var(--accent);
}

/* Hamburger Button */
.hamburger-btn {
  display: none;
  flex-direction: column;
  justify-content: center;
  align-items: center;
  gap: 5px;
  width: 44px;
  height: 44px;
  background: var(--bg-tertiary);
  border: 1px solid var(--border);
  border-radius: 0.5rem;
  cursor: pointer;
  padding: 10px;
}

.hamburger-btn span {
  display: block;
  width: 20px;
  height: 2px;
  background: var(--text-secondary);
  border-radius: 1px;
  transition: all 0.3s;
}

.hamburger-btn:hover {
  background: var(--accent-soft);
  border-color: var(--accent);
}

.hamburger-btn:hover span {
  background: var(--accent);
}

.hamburger-btn.active span:nth-child(1) {
  transform: rotate(45deg) translate(5px, 5px);
}

.hamburger-btn.active span:nth-child(2) {
  opacity: 0;
}

.hamburger-btn.active span:nth-child(3) {
  transform: rotate(-45deg) translate(5px, -5px);
}

/* Mobile Menu Overlay */
.mobile-menu-overlay {
  display: none;
  position: fixed;
  top: 60px;
  left: 0;
  right: 0;
  bottom: 0;
  background: rgba(0, 0, 0, 0.5);
  z-index: 99;
  opacity: 0;
  visibility: hidden;
  transition: opacity 0.3s, visibility 0.3s;
}

.mobile-menu-overlay.open {
  opacity: 1;
  visibility: visible;
}

.mobile-menu {
  background: var(--bg-primary);
  border-bottom: 1px solid var(--border);
  padding: 1rem;
  display: flex;
  flex-direction: column;
  gap: 0.25rem;
}

.mobile-menu a {
  display: block;
  padding: 0.875rem 1rem;
  color: var(--text-secondary);
  font-weight: 500;
  border-radius: 0.5rem;
  transition: all 0.2s;
}

.mobile-menu a:hover,
.mobile-menu a.router-link-active {
  background: var(--accent-soft);
  color: var(--accent);
}

.mobile-theme-toggle {
  display: flex;
  align-items: center;
  gap: 0.5rem;
  padding: 0.875rem 1rem;
  margin-top: 0.5rem;
  background: var(--bg-tertiary);
  border: 1px solid var(--border);
  border-radius: 0.5rem;
  color: var(--text-secondary);
  font-size: 0.95rem;
  font-weight: 500;
  width: 100%;
  justify-content: center;
}

.mobile-theme-toggle:hover {
  background: var(--accent-soft);
  border-color: var(--accent);
  color: var(--accent);
}

/* The full header (an admin's nav, search, booru picker, user name, Log out,
   theme toggle) needs ~1650px: first the user name (and the picker's label) go,
   then the links move together, then the nav and account buttons move into the
   menu, so the header never makes the page scroll sideways. */
@media (max-width: 1700px) {
  .current-user {
    display: none;
  }
}

@media (min-width: 1341px) and (max-width: 1500px) {
  .header-left {
    gap: 1rem;
  }

  .main-nav {
    gap: 0;
  }

  .main-nav a {
    padding: 0.5rem 0.6rem;
  }
}

@media (max-width: 1340px) {
  .hamburger-btn {
    display: flex;
  }

  .mobile-menu-overlay {
    display: block;
  }

  .desktop-nav,
  .app-header .header-logout, /* over .btn, whose styles load later */
  .desktop-theme-toggle {
    display: none;
  }

  .mobile-menu {
    margin-left: auto;
    max-width: 320px;
    border-left: 1px solid var(--border);
  }
}

@media (max-width: 768px) {
  .mobile-menu {
    max-width: none;
    border-left: none;
  }

  .app-header {
    padding: 0 1rem;
  }

  .header-left {
    gap: 1rem;
  }

  .logo {
    font-size: 1.2rem;
  }

  .logo-ears {
    width: 18px;
    height: 12px;
  }

  .logo-ears::before,
  .logo-ears::after {
    width: 8px;
    height: 12px;
  }
}

@media (max-width: 480px) {
  .app-header {
    padding: 0 0.75rem;
  }

  .logo {
    font-size: 1.1rem;
  }

  .logo-ears {
    width: 16px;
    height: 10px;
  }

  .logo-ears::before,
  .logo-ears::after {
    width: 7px;
    height: 10px;
  }
}
</style>
