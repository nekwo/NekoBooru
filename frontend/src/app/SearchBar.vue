<template>
  <div class="search-bar">
    <input
      ref="inputEl"
      type="text"
      v-model="searchQuery"
      :placeholder="searchPlaceholder"
      @keydown.enter.prevent="onEnter"
      @keydown.down.prevent="onArrowDown"
      @keydown.up.prevent="onArrowUp"
      @input="onInput"
      @focus="inputFocused = true"
      @blur="inputFocused = false"
    />
    <!-- Open only while the input has focus; pressing on the list must not take it before the click lands. -->
    <ul v-if="inputFocused && (suggestions.length > 0 || unanswered.length > 0)" class="suggestions" @mousedown.prevent>
      <li
        v-for="(tag, index) in suggestions"
        :key="tag.name"
        @click="onSuggestionClick(tag)"
        @mouseenter="selectedIndex = index"
        :class="{ selected: index === selectedIndex }"
        :style="{ borderLeftColor: tag.categoryColor }"
      >
        <span class="tag-name">{{ spelling(tag) }}</span>
        <span v-if="tag.remote" class="tag-count remote" :title="`Not in your library. ${tag.remoteCount} posts on ${tag.source}.`">{{ booruCount(tag) }}</span>
        <span v-else class="tag-count">{{ tag.usageCount }}</span>
      </li>
      <BoorusUnanswered :boorus="unanswered" />
    </ul>
  </div>
</template>

<script setup>
import { computed, onMounted, onUnmounted, ref, watch } from 'vue'
import { useRouter } from 'vue-router'
import { useAuthStore } from '../account'
import { usePostsStore } from '../posts'
import { booruCount, BoorusUnanswered, createTagLookup, keepChosen, useTagsStore } from '../tags'
import { api } from '../api'
import { booruSearchTag, searchTerms, sourcesInAddress, useRemoteSourcesStore } from '../boorus'

const router = useRouter()
const tagsStore = useTagsStore()
const postsStore = usePostsStore()
const authStore = useAuthStore()
const remoteSources = useRemoteSourcesStore()

const inputEl = ref(null)
const searchQuery = ref('')
const suggestions = ref([])
const unanswered = ref([])
const selectedIndex = ref(-1)
const inputFocused = ref(false)
const semanticSearchEnabled = ref(false)
const SEARCH_PREDICTION_KEY = 'nekobooru.searchPredictionEnabled'
const NAME_PART_AUTOCOMPLETE_KEY = 'nekobooru.namePartAutocompleteEnabled'
let debounceTimer = null
let autoRouteQuery = ''

const boorusSearched = computed(() => authStore.canBrowseBoorus && remoteSources.remoteSites.length > 0)
const searchPlaceholder = computed(() =>
  semanticSearchEnabled.value ? 'Search tags or phrases~ nyaa' : 'Search tags~ nyaa'
)

onMounted(() => {
  loadSemanticSearchSetting()
  window.addEventListener('nekobooru:semantic-search-setting', onSemanticSearchSettingChanged)
})

onUnmounted(() => {
  closeSuggestions()
  window.removeEventListener('nekobooru:semantic-search-setting', onSemanticSearchSettingChanged)
})

async function loadSemanticSearchSetting() {
  try {
    const settings = await api.getAutoTagSettings()
    semanticSearchEnabled.value = settings.semanticSearchEnabled === true
  } catch (e) {
    semanticSearchEnabled.value = false
  }
}

function onSemanticSearchSettingChanged(event) {
  semanticSearchEnabled.value = event.detail?.enabled === true
}

const lookup = createTagLookup(tagsStore)

// The booru spelling, brackets and all: the library finds thomas_(aoakumasan)
// as well as its stored thomas_aoakumasan, but a booru only knows the former.
function spelling(tag) {
  return booruSearchTag(tag.name, tag.displayName)
}

// The terms as typed so far; the last is '' after a trailing space.
function typedTerms() {
  const terms = searchTerms(searchQuery.value, { typing: true })
  return !terms.length || /\s$/.test(searchQuery.value) ? [...terms, ''] : terms
}

// The tag being typed; '' when there is none.
function typedTag() {
  return typedTerms().at(-1).replace(/^-/, '')
}

function onInput() {
  clearTimeout(debounceTimer)
  lookup.cancel()
  selectedIndex.value = -1
  debounceTimer = setTimeout(() => {
    const tag = typedTag()
    if (!tag) {
      closeSuggestions()
      return
    }
    lookup.look(tag, autocompleteOptions(), (found, { first, done, unanswered: silent }) => {
      if (first) selectedIndex.value = -1
      suggestions.value = keepChosen(suggestions.value, selectedIndex.value, found)
      unanswered.value = silent
      if (done || found.length) applyAutomaticSearch()
    })
  }, 150)
}

function closeSuggestions() {
  clearTimeout(debounceTimer)
  lookup.cancel()
  suggestions.value = []
  unanswered.value = []
  selectedIndex.value = -1
}

function autocompleteOptions() {
  return {
    nameParts: localStorage.getItem(NAME_PART_AUTOCOMPLETE_KEY) === 'true',
    library: postsStore.library,
    // Worth a suggestion only where it is searched for. The server acts on it
    // when booru suggestions are switched on.
    boorus: boorusSearched.value,
  }
}

function selectTag(tag) {
  const words = typedTerms()
  words[words.length - 1] = (words.at(-1).startsWith('-') ? '-' : '') + spelling(tag)
  searchQuery.value = words.join(' ') + ' '
  // Auto-search once a suggestion is chosen (click or arrow+enter)
  search()
}

function onSuggestionClick(tag) {
  selectTag(tag)
  inputEl.value?.blur()
}

function onArrowDown() {
  if (suggestions.value.length > 0) {
    selectedIndex.value = (selectedIndex.value + 1) % suggestions.value.length
  }
}

function onArrowUp() {
  if (suggestions.value.length > 0) {
    selectedIndex.value = selectedIndex.value <= 0
      ? suggestions.value.length - 1
      : selectedIndex.value - 1
  }
}

function onEnter() {
  const chosen = suggestions.value[selectedIndex.value] || completion()
  if (chosen) selectTag(chosen)
  else search()
}

// The suggestion that Enter takes without one being chosen: never one for the letters before.
// A booru may well have the typed tag that the library lacks, so there only that very tag counts.
function completion() {
  const typed = typedTag()
  if (semanticSearchEnabled.value || !lookup.isFor(typed)) return null
  return sameTag(typed) || (boorusSearched.value ? null : suggestions.value[0])
}

function sameTag(typed) {
  const name = typed.toLowerCase()
  return suggestions.value.find((tag) => tag.name === name || spelling(tag) === name)
}

function applyAutomaticSearch() {
  if (localStorage.getItem(SEARCH_PREDICTION_KEY) !== 'true') return
  const query = semanticSearchEnabled.value ? searchQuery.value.trim() : predictedSearchQuery()
  if (!query || query === (router.currentRoute.value.query.q || '')) return
  autoRouteQuery = query
  openSearch(query)
}

// Another search stays in the library chosen on the home page, and from there on the
// boorus its address names.
function openSearch(q) {
  const { name, query } = router.currentRoute.value
  router.push({ path: '/', query: { q, library: postsStore.library || undefined, ...(name === 'home' && sourcesInAddress(query)) } })
}

function predictedSearchQuery() {
  const top = sameTag(typedTag()) || suggestions.value[0]
  const words = searchTerms(searchQuery.value, { typing: true })
  const lastWord = words[words.length - 1] || ''
  const plainWord = lastWord.startsWith('-') ? lastWord.slice(1) : lastWord
  if (!plainWord) return ''
  if (plainWord.includes(':') && top?.name !== plainWord) return ''
  // No tag like it: then the results are to say so, not to stay those of the letters before.
  if (!top) return words.join(' ')
  words[words.length - 1] = lastWord.startsWith('-') ? `-${spelling(top)}` : spelling(top)
  return words.join(' ').trim()
}

function search() {
  closeSuggestions()
  openSearch(searchTerms(searchQuery.value).join(' '))
}

// Sync with route query
watch(
  () => router.currentRoute.value.query.q,
  (q) => {
    if (inputFocused.value && q === autoRouteQuery) return
    if (q !== undefined) {
      searchQuery.value = q
    }
  },
  { immediate: true }
)
</script>

<style scoped>
.search-bar {
  position: relative;
  width: 300px;
  flex-shrink: 1;
  min-width: 0;
}

.search-bar input {
  width: 100%;
  padding: 0.5rem 1rem;
  border: 1px solid var(--border);
  border-radius: 2rem;
  background: var(--bg-primary);
  color: var(--text-primary);
  font-size: 0.9rem;
}

.suggestions {
  position: absolute;
  top: 100%;
  left: 0;
  right: 0;
  background: var(--bg-secondary);
  border: 1px solid var(--border);
  border-radius: 0.5rem;
  margin-top: 0.25rem;
  list-style: none;
  max-height: 300px;
  overflow-y: auto;
  z-index: 100;
  box-shadow: 0 4px 12px var(--shadow);
}

.suggestions li {
  padding: 0.5rem 0.75rem;
  cursor: pointer;
  display: flex;
  justify-content: space-between;
  border-left: 3px solid transparent;
  color: var(--text-primary);
}

.suggestions li:hover,
.suggestions li.selected {
  background: var(--bg-tertiary);
}

.tag-count {
  color: var(--text-secondary);
  font-size: 0.875rem;
}

.tag-count.remote {
  font-size: 0.75rem;
  opacity: 0.8;
  white-space: nowrap;
}

@media (max-width: 768px) {
  .search-bar {
    width: auto;
    flex: 1;
    max-width: 200px;
  }

  .search-bar input {
    padding: 0.5rem 0.75rem;
    font-size: 0.875rem;
  }

  .suggestions {
    position: fixed;
    top: 60px; /* below the sticky 60px header instead of 100% of the viewport */
    left: 0.5rem;
    right: 0.5rem;
    width: auto;
    max-height: 50vh;
  }
}

@media (max-width: 480px) {
  .search-bar {
    max-width: 150px;
  }

  .search-bar input {
    padding: 0.4rem 0.6rem;
    font-size: 0.8rem;
  }
}
</style>
