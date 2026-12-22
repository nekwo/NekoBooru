<template>
  <section>
    <h2>What admins did</h2>
    <p class="note">Nothing here can be changed or deleted.</p>

    <ol v-if="entries.length" class="log card">
      <li v-for="entry in entries" :key="entry.id">
        <span><strong>{{ entry.admin }}</strong> {{ actionInWords(entry) }}</span>
        <time :datetime="entry.at">{{ serverTime(entry.at).toLocaleString([], { dateStyle: 'medium', timeStyle: 'short' }) }}</time>
      </li>
    </ol>
    <p v-if="state === 'loading'" class="note" role="status">Loading…</p>
    <div v-else-if="state === 'failed'" class="row">
      <p class="problem" role="alert">{{ entries.length ? 'The older ones' : 'The list' }} could not be loaded.</p>
      <button type="button" class="btn btn-secondary btn-sm" @click="loadOlder">Try again</button>
    </div>
    <button v-else-if="more" type="button" class="btn btn-secondary" @click="loadOlder">Show older</button>
    <p v-else-if="!entries.length" class="note">Nothing yet.</p>
  </section>
</template>

<script setup>
import { onMounted, ref } from 'vue'
import { api } from '../api'
import { serverTime } from '../ui'
import { actionInWords } from './adminActions.js'

const entries = ref([])
const more = ref(false)
const state = ref('loading')

async function loadOlder() {
  state.value = 'loading'
  try {
    const page = await api.getAdminLog(entries.value.at(-1)?.id)
    entries.value.push(...page.entries)
    more.value = page.more
    state.value = 'ready'
  } catch {
    state.value = 'failed'
  }
}

onMounted(loadOlder)
</script>

<style scoped src="./admin.css"></style>

<style scoped>
.log {
  margin: 1rem 0;
  padding: 0;
  list-style: none;
}

.log li {
  display: flex;
  flex-wrap: wrap;
  justify-content: space-between;
  gap: 0.1rem 1rem;
  padding: 0.6rem 1rem;
}

.log li + li {
  border-top: 1px solid var(--border);
}

.log span {
  min-width: 0;
  overflow-wrap: anywhere;
}

time {
  color: var(--text-secondary);
  font-size: 0.85rem;
}
</style>
