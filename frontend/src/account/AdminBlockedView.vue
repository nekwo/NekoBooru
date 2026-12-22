<template>
  <section>
    <h2>Blocked files</h2>
    <p class="note">Nobody can add these to a library here, by upload, link or import. A file is blocked when a post is removed with “Remove and block”.</p>

    <p v-if="state === 'loading'" class="note" role="status">Loading…</p>
    <div v-else-if="state === 'failed'" class="row">
      <p class="problem" role="alert">The list could not be loaded.</p>
      <button type="button" class="btn btn-secondary btn-sm" @click="load">Try again</button>
    </div>
    <p v-else-if="!files.length" class="note">No file is blocked.</p>
    <ul v-else class="blocked card">
      <li v-for="file in files" :key="file.sha256">
        <span>
          <code>{{ file.sha256 }}</code>
          <small v-if="file.reason">{{ file.reason }}</small>
          <small v-if="file.at">Blocked on {{ serverTime(file.at).toLocaleDateString() }}{{ file.blockedBy ? ` by ${file.blockedBy}` : '' }}</small>
        </span>
        <button type="button" class="btn btn-secondary btn-sm" :aria-label="`Unblock ${file.sha256}`" @click="ask(file)">Unblock</button>
      </li>
    </ul>

    <AdminDialog v-if="asked" title="Unblock this file?" action="Unblock" :busy="busy" :error="error" @close="asked = null" @confirm="unblock">
      <p>It can be added again. What was removed does not come back by itself.</p>
    </AdminDialog>
  </section>
</template>

<script setup>
import { onMounted, ref } from 'vue'
import { api } from '../api'
import { serverTime } from '../ui'
import AdminDialog from './AdminDialog.vue'

const files = ref([])
const state = ref('loading')
const asked = ref(null)
const busy = ref(false)
const error = ref('')

async function load() {
  state.value = 'loading'
  try {
    files.value = await api.getBlockedFiles()
    state.value = 'ready'
  } catch {
    state.value = 'failed'
  }
}

function ask(file) {
  error.value = ''
  asked.value = file
}

async function unblock() {
  const { sha256 } = asked.value
  busy.value = true
  error.value = ''
  try {
    await api.unblockFile(sha256)
    files.value = files.value.filter((file) => file.sha256 !== sha256)
    asked.value = null
  } catch (err) {
    error.value = err.message || 'The file could not be unblocked.'
  } finally {
    busy.value = false
  }
}

onMounted(load)
</script>

<style scoped src="./admin.css"></style>

<style scoped>
.blocked {
  margin: 1rem 0;
  padding: 0;
  list-style: none;
}

.blocked li {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 1rem;
  padding: 0.7rem 1rem;
}

.blocked li + li {
  border-top: 1px solid var(--border);
}

.blocked span {
  min-width: 0;
}

.blocked code {
  font-size: 0.85rem;
  overflow-wrap: anywhere;
}

.blocked small {
  display: block;
  color: var(--text-secondary);
}
</style>
