<template>
  <div class="alias-sync">
    <h2>Sync aliases from Danbooru</h2>
    <p class="hint">
      Danbooru renames tags by aliasing the old name to the new one, and still finds posts by the old
      name. This reads Danbooru's current aliases and shows what they would change here. Nothing
      changes until you apply.
    </p>

    <button class="btn" :disabled="loading || applying" @click="loadPreview">
      {{ loading ? "Reading Danbooru's aliases..." : preview ? 'Preview again' : 'Preview changes' }}
    </button>
    <p v-if="error" class="sync-error">{{ error }}</p>
    <p v-if="result" class="sync-result">{{ result }}</p>

    <template v-if="preview">
      <p class="sync-summary">
        Danbooru has {{ preview.fetched.toLocaleString() }} active aliases. For {{ library === 'server' ? 'the server library' : 'your library' }}:
        {{ countLabel(preview.counts.merge, 'merge') }},
        {{ countLabel(preview.counts.rename, 'rename') }} and
        {{ countLabel(preview.counts.alias, 'new search alias', 'new search aliases') }}.
      </p>

      <template v-if="changes.length">
        <div class="sync-toolbar">
          <input v-model="filter" type="search" placeholder="Filter by tag name" />
          <button class="btn btn-secondary btn-sm" @click="setAll(true)">Select all</button>
          <button class="btn btn-secondary btn-sm" @click="setAll(false)">Select none</button>
        </div>
        <div class="sync-table-container">
          <table class="sync-table">
            <thead>
              <tr>
                <th></th>
                <th>Old name</th>
                <th></th>
                <th>New name</th>
                <th>What happens</th>
              </tr>
            </thead>
            <tbody>
              <tr v-for="item in visibleChanges" :key="item.alias">
                <td><input v-model="selected[item.alias]" type="checkbox" :aria-label="`Apply ${item.alias}`" /></td>
                <td>{{ item.alias }}</td>
                <td class="arrow">&#8594;</td>
                <td>{{ item.target }}</td>
                <td class="sync-effect">{{ effect(item) }}</td>
              </tr>
            </tbody>
          </table>
        </div>
      </template>

      <label v-if="searchAliases.length" class="sync-aliases-toggle">
        <input v-model="includeSearchAliases" type="checkbox" />
        Add {{ countLabel(searchAliases.length, 'search alias', 'search aliases') }}: old Danbooru names
        that will find your existing tags. No posts change.
      </label>
      <details v-if="searchAliases.length" class="sync-aliases-list">
        <summary>Show them</summary>
        <ul>
          <li v-for="item in visibleSearchAliases" :key="item.alias">
            {{ item.alias }} <span class="arrow">&#8594;</span> {{ item.target }}
          </li>
        </ul>
        <p v-if="filteredSearchAliases.length > visibleSearchAliases.length" class="hint">
          and {{ (filteredSearchAliases.length - visibleSearchAliases.length).toLocaleString() }} more
        </p>
      </details>

      <button class="btn sync-apply" :disabled="!chosenPairs.length || applying" @click="apply">
        {{ applying ? 'Applying...' : `Apply ${countLabel(chosenPairs.length, 'change')}` }}
      </button>
    </template>
  </div>
</template>

<script setup>
import { computed, ref } from 'vue'
import api from '../api'

// Whose tags to compare; undefined for your own.
const props = defineProps({ library: { type: String, default: undefined } })

const emit = defineEmits(['applied'])

// The search-alias list can run to thousands; show a page of it.
const ALIAS_LIST_LIMIT = 300

const preview = ref(null)
const loading = ref(false)
const applying = ref(false)
const error = ref('')
const result = ref('')
const filter = ref('')
const selected = ref({})
const includeSearchAliases = ref(true)

const changes = computed(() => (preview.value?.items || []).filter((item) => item.action !== 'alias'))
const searchAliases = computed(() => (preview.value?.items || []).filter((item) => item.action === 'alias'))

function matches(item) {
  const needle = filter.value.trim().toLowerCase()
  return !needle || item.alias.includes(needle) || item.target.includes(needle)
}

const visibleChanges = computed(() => changes.value.filter(matches))
const filteredSearchAliases = computed(() => searchAliases.value.filter(matches))
const visibleSearchAliases = computed(() => filteredSearchAliases.value.slice(0, ALIAS_LIST_LIMIT))

const chosenPairs = computed(() => [
  ...changes.value.filter((item) => selected.value[item.alias]),
  ...(includeSearchAliases.value ? searchAliases.value : []),
].map(({ alias, target }) => ({ alias, target })))

function countLabel(count, singular, plural = `${singular}s`) {
  return `${Number(count || 0).toLocaleString()} ${count === 1 ? singular : plural}`
}

function effect(item) {
  if (item.action === 'rename') return `renames the tag (${countLabel(item.posts, 'post')})`
  return `moves ${countLabel(item.posts, 'post')} onto it (has ${Number(item.targetPosts).toLocaleString()})`
}

function setAll(value) {
  // Only what the filter shows, so "select none" then a filter then "select
  // all" picks just those.
  for (const item of visibleChanges.value) selected.value[item.alias] = value
}

async function loadPreview() {
  loading.value = true
  error.value = ''
  result.value = ''
  try {
    preview.value = await api.previewDanbooruAliasSync(props.library)
    selected.value = Object.fromEntries(changes.value.map((item) => [item.alias, true]))
    includeSearchAliases.value = true
  } catch (e) {
    error.value = `Could not preview: ${e.message}`
  } finally {
    loading.value = false
  }
}

async function apply() {
  const pairs = chosenPairs.value
  if (!pairs.length) return
  const moving = changes.value.filter((item) => selected.value[item.alias]).length
  if (moving && !confirm(`Merge or rename ${countLabel(moving, 'tag')}? Moved posts do not move back on their own.`)) return
  applying.value = true
  error.value = ''
  try {
    const summary = await api.applyDanbooruAliasSync(pairs, props.library)
    const failed = summary.failed?.length ? `; ${summary.failed.length} failed (${summary.failed[0].alias}: ${summary.failed[0].error})` : ''
    result.value = `Merged ${countLabel(summary.merged, 'tag')} (${countLabel(summary.movedPosts, 'post')} moved), `
      + `renamed ${countLabel(summary.renamed, 'tag')}, added ${countLabel(summary.aliased, 'search alias', 'search aliases')}${failed}.`
    preview.value = null
    emit('applied', summary)
  } catch (e) {
    error.value = `Could not apply: ${e.message}`
  } finally {
    applying.value = false
  }
}
</script>

<style scoped>
.alias-sync {
  margin-top: 3rem;
}

.alias-sync h2 {
  margin-bottom: 0.5rem;
}

.hint {
  color: var(--text-secondary);
  font-size: 0.875rem;
  margin-bottom: 1rem;
}

.sync-error {
  margin-top: 0.75rem;
  color: #ef4444;
}

.sync-result,
.sync-summary {
  margin-top: 0.75rem;
  color: var(--text-primary);
}

.sync-toolbar {
  display: flex;
  gap: 0.5rem;
  align-items: center;
  margin: 0.75rem 0;
}

.sync-toolbar input {
  width: 250px;
}

.sync-table-container {
  max-height: 420px;
  overflow: auto;
  border: 1px solid var(--border);
  border-radius: 0.25rem;
}

.sync-table {
  width: 100%;
  border-collapse: collapse;
  color: var(--text-primary);
}

.sync-table th,
.sync-table td {
  padding: 0.4rem 0.6rem;
  text-align: left;
  border-bottom: 1px solid var(--border);
}

.sync-table th {
  position: sticky;
  top: 0;
  background: var(--bg-secondary);
}

.sync-effect {
  color: var(--text-secondary);
  font-size: 0.875rem;
}

.arrow {
  color: var(--text-secondary);
}

.sync-aliases-toggle {
  display: block;
  margin-top: 1rem;
  color: var(--text-primary);
}

.sync-aliases-list {
  margin-top: 0.5rem;
  color: var(--text-primary);
}

.sync-aliases-list ul {
  max-height: 240px;
  overflow: auto;
  margin: 0.5rem 0;
  padding-left: 1.25rem;
  font-size: 0.875rem;
}

.sync-apply {
  display: block;
  margin-top: 1rem;
}
</style>
