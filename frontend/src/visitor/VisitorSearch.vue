<template>
  <form class="visitor-search" role="search" @submit.prevent="submit">
    <div class="field">
      <input
        ref="input"
        v-model="text"
        type="search"
        enterkeyhint="search"
        placeholder="Search by tag"
        aria-label="Search this booru by tag"
        autocomplete="off"
        autocapitalize="off"
        spellcheck="false"
        role="combobox"
        aria-autocomplete="list"
        aria-controls="tag-suggestions"
        :aria-expanded="open"
        :aria-activedescendant="chosen >= 0 ? `tag-suggestion-${chosen}` : undefined"
        @input="suggestSoon"
        @keydown.down.prevent="move(1)"
        @keydown.up.prevent="move(-1)"
        @keydown.esc="onEscape"
        @blur="clear"
      />
      <ul v-show="open" id="tag-suggestions" role="listbox" aria-label="Tags" @mousedown.prevent>
        <li
          v-for="(tag, index) in suggestions"
          :id="`tag-suggestion-${index}`"
          :key="tag.name"
          role="option"
          :aria-selected="index === chosen"
          @click="take(tag)"
        >
          <span :style="{ '--tag': tag.color }">{{ tagLabel(tag) }}</span>
          <small v-if="tag.count != null">{{ tag.count.toLocaleString() }}</small>
        </li>
      </ul>
    </div>
    <button type="submit" class="btn">Search</button>
  </form>
</template>

<script setup>
import { computed, onBeforeUnmount, ref, watch } from 'vue'
import { publicBooruApi } from '../api'
import { booruSearchTag, searchTerms } from '../boorus'
import { tagLabel } from '../tags'

const props = defineProps({
  // The booru whose tags are suggested, and the search its page shows now.
  name: { type: String, required: true },
  query: { type: String, required: true },
})
const emit = defineEmits(['search'])

const input = ref(null)
const text = ref(props.query)
watch(() => props.query, (query) => { text.value = query })

const suggestions = ref([])
const chosen = ref(-1)
const open = computed(() => suggestions.value.length > 0)
let timer = null
let latest = 0

function clear() {
  clearTimeout(timer)
  latest += 1
  suggestions.value = []
  chosen.value = -1
}
onBeforeUnmount(clear)

// The words before the one being typed, and that one without its minus.
function typing() {
  const terms = /\s$/.test(text.value) ? [] : searchTerms(text.value, { typing: true })
  const last = terms.at(-1) || ''
  return { before: terms.slice(0, -1), minus: last.startsWith('-') ? '-' : '', word: last.replace(/^-/, '') }
}

function suggestSoon() {
  clearTimeout(timer)
  timer = setTimeout(suggest, 200)
}

async function suggest() {
  const { word } = typing()
  if (!word) return clear()
  const asked = ++latest
  // Without suggestions the search still works, so a failure here says nothing.
  const answer = await publicBooruApi.getTags(props.name, word).catch(() => null)
  if (asked !== latest) return
  suggestions.value = answer?.tags || []
  chosen.value = -1
}

function move(by) {
  const count = suggestions.value.length
  if (count) chosen.value = (chosen.value + by + (chosen.value < 0 && by < 0 ? 1 : 0) + count) % count
}

function take(tag) {
  const { before, minus } = typing()
  text.value = [...before, minus + booruSearchTag(tag.name, tag.displayName)].join(' ')
  submit()
}

function submit() {
  const tag = suggestions.value[chosen.value]
  if (tag) {
    clear()
    return take(tag)
  }
  clear()
  emit('search', searchTerms(text.value).join(' '))
}

// Closes the list first; the next one is for the page.
function onEscape(event) {
  if (!open.value) return
  event.preventDefault()
  event.stopPropagation()
  clear()
}

defineExpose({ focus: () => input.value?.focus() })
</script>

<style scoped>
.visitor-search {
  display: flex;
  gap: 0.5rem;
  max-width: 38rem;
}

.field {
  position: relative;
  flex: 1;
  min-width: 0;
}

.field input {
  width: 100%;
  height: 100%;
  padding: 0.7rem 0.9rem;
  /* Smaller, and a phone zooms the page when the field is tapped. */
  font-size: 1rem;
}

.field ul {
  position: absolute;
  z-index: 10;
  top: calc(100% + 0.25rem);
  left: 0;
  right: 0;
  max-height: 60vh;
  overflow-y: auto;
  border: 1px solid var(--border);
  border-radius: 0.5rem;
  background: var(--bg-card);
  box-shadow: 0 8px 24px var(--shadow-lg);
  list-style: none;
}

.field li {
  display: flex;
  justify-content: space-between;
  gap: 1rem;
  padding: 0.6rem 0.9rem;
  cursor: pointer;
  overflow-wrap: anywhere;
}

.field li:hover,
.field li[aria-selected='true'] {
  background: var(--bg-tertiary);
}

.field li span {
  color: color-mix(in srgb, var(--tag, var(--accent)) 60%, var(--text-primary));
}

.field li small {
  color: var(--text-secondary);
  font-variant-numeric: tabular-nums;
}
</style>
