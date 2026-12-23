<template>
  <div class="pools-view">
    <div class="header">
      <h1>Pools</h1>
      <button class="btn" @click="showCreateModal = true">Create Pool</button>
    </div>

    <Pagination :model-value="page" :pages="pages" :disabled="loading" @update:model-value="goTo" />

    <div class="pools-grid">
      <router-link
        v-for="pool in pools"
        :key="pool.id"
        :to="`/pool/${pool.id}`"
        class="pool-card"
      >
        <h3>{{ pool.name }}</h3>
        <p class="pool-desc">{{ pool.description || 'No description' }}</p>
        <div class="pool-meta">
          <span>{{ pool.postCount }} posts</span>
          <span v-if="pool.sharedBy">{{ ownerLabel(pool, auth.user?.serverLibrary) }}</span>
          <span>{{ formatDate(pool.createdAt) }}</span>
        </div>
      </router-link>
    </div>

    <Pagination v-if="pages > 1" :model-value="page" :pages="pages" :disabled="loading" @update:model-value="goTo" />

    <div v-if="failed" class="empty-state">
      <p role="alert">The pools could not be loaded.</p>
      <button type="button" class="btn btn-secondary" @click="fetchPools">Try again</button>
    </div>
    <div v-else-if="pools.length === 0 && !loading" class="empty-state">
      <div class="neko-face">(=^&#xB7;&#x2D8;&#xB7;^=)&#x270B;</div>
      No pools yet. Create one to organize your posts!
    </div>

    <!-- Create Modal -->
    <div v-if="showCreateModal" class="modal-overlay" @click.self="showCreateModal = false">
      <div class="modal">
        <h2>Create Pool</h2>
        <div class="form-group">
          <label>Name</label>
          <input v-model="newPool.name" placeholder="Pool name" />
        </div>
        <div class="form-group">
          <label>Description</label>
          <textarea v-model="newPool.description" placeholder="Description (optional)" rows="3"></textarea>
        </div>
        <ManagedLibraryChoice v-model="newPool.library" class="form-group" label="In" />
        <div class="modal-actions">
          <button class="btn btn-secondary" @click="showCreateModal = false">Cancel</button>
          <button class="btn" @click="createPool" :disabled="!newPool.name.trim()">Create</button>
        </div>
      </div>
    </div>
  </div>
</template>

<script setup>
import { computed, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import api from '../api'
import { Pagination, serverTime } from '../ui'
import { ManagedLibraryChoice, useAuthStore } from '../account'
import { ownerLabel } from '../posts'

const PER_PAGE = 20

const route = useRoute()
const router = useRouter()
const auth = useAuthStore()

const pools = ref([])
const total = ref(0)
const loading = ref(true)
const failed = ref(false)
// In the address, so that coming back from a pool shows the same page.
const page = computed(() => Number.parseInt(route.query.page, 10) || 1)
const pages = computed(() => Math.ceil(total.value / PER_PAGE))
const showCreateModal = ref(false)
const newPool = ref({ name: '', description: '', library: 'mine' })

const ownRouteName = route.name
watch(page, () => { if (route.name === ownRouteName) fetchPools() }, { immediate: true })

async function fetchPools() {
  const asked = page.value
  loading.value = true
  failed.value = false
  try {
    const result = await api.getPools({ page: asked, limit: PER_PAGE })
    if (asked !== page.value) return
    pools.value = result.results
    total.value = result.total
  } catch (e) {
    if (asked !== page.value) return
    console.error('Failed to fetch pools:', e)
    pools.value = []
    failed.value = true
  }
  loading.value = false
}

function goTo(wanted) {
  window.scrollTo({ top: 0 })
  router.push({ query: { ...route.query, page: wanted > 1 ? wanted : undefined } })
}

async function createPool() {
  if (!newPool.value.name.trim()) return
  try {
    const pool = await api.createPool(newPool.value)
    showCreateModal.value = false
    newPool.value = { name: '', description: '', library: 'mine' }
    router.push(`/pool/${pool.id}`)
  } catch (e) {
    alert('Failed to create pool: ' + e.message)
  }
}

function formatDate(dateStr) {
  return serverTime(dateStr).toLocaleDateString()
}
</script>

<style scoped>
.pools-view {
  max-width: 1200px;
}

.header {
  display: flex;
  justify-content: space-between;
  align-items: center;
  margin-bottom: 1.5rem;
}

.pools-grid {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(280px, 1fr));
  gap: 1rem;
}

.pool-card {
  background: var(--bg-secondary);
  border-radius: 0.5rem;
  padding: 1.25rem;
  transition: transform 0.2s, box-shadow 0.2s;
  color: inherit;
}

.pool-card:hover {
  transform: translateY(-2px);
  box-shadow: 0 4px 12px var(--shadow);
}

.pool-card h3 {
  margin-bottom: 0.5rem;
  color: var(--text-primary);
}

.pool-desc {
  color: var(--text-secondary);
  font-size: 0.875rem;
  margin-bottom: 1rem;
  display: -webkit-box;
  -webkit-line-clamp: 2;
  -webkit-box-orient: vertical;
  overflow: hidden;
}

.pool-meta {
  display: flex;
  flex-wrap: wrap;
  gap: 0.25rem 0.75rem;
  justify-content: space-between;
  font-size: 0.75rem;
}

.pool-meta span {
  color: var(--text-secondary);
}

.empty-state {
  text-align: center;
  padding: 3rem;
  color: var(--text-secondary);
}

.empty-state p {
  margin-bottom: 1rem;
}

.neko-face {
  font-size: 2rem;
  color: var(--text-muted);
  margin-bottom: 0.5rem;
  user-select: none;
}

.modal-overlay {
  position: fixed;
  top: 0;
  left: 0;
  right: 0;
  bottom: 0;
  background: rgba(0, 0, 0, 0.5);
  display: flex;
  align-items: center;
  justify-content: center;
  z-index: 1000;
}

.modal {
  background: var(--bg-primary);
  border-radius: 0.5rem;
  padding: 1.5rem;
  width: 400px;
  max-width: 90vw;
}

.modal h2 {
  margin-bottom: 1rem;
}

.form-group {
  margin-bottom: 1rem;
}

.form-group label {
  display: block;
  margin-bottom: 0.25rem;
  font-weight: 500;
}

.form-group input,
.form-group textarea {
  width: 100%;
}

.modal-actions {
  display: flex;
  justify-content: flex-end;
  gap: 0.5rem;
  margin-top: 1rem;
}
</style>
