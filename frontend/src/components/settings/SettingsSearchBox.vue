<template>
  <div class="settings-search" role="search">
    <label class="visually-hidden" for="settings-search">Search settings</label>
    <input
      id="settings-search"
      ref="input"
      :value="modelValue"
      type="text"
      placeholder="Search settings"
      autocomplete="off"
      spellcheck="false"
      aria-describedby="settings-search-result"
      aria-keyshortcuts="/"
      @input="$emit('update:modelValue', $event.target.value)"
      @keydown.esc.prevent="onEscape"
    />
    <button v-if="modelValue" type="button" class="search-clear" aria-label="Clear search" @click="clear">✕</button>
    <kbd v-else aria-hidden="true" title="Press / to search">/</kbd>
    <p id="settings-search-result" class="search-result" role="status">{{ summary }}</p>
  </div>
</template>

<script setup>
import { onMounted, onUnmounted, ref } from 'vue'

const props = defineProps({
  modelValue: { type: String, default: '' },
  // How many settings match, in words. Read out by screen readers.
  summary: { type: String, default: '' },
})
const emit = defineEmits(['update:modelValue'])

const input = ref(null)

function clear() {
  emit('update:modelValue', '')
  input.value.focus()
}

function onEscape() {
  if (props.modelValue) clear()
  else input.value.blur()
}

function onShortcut(event) {
  if (event.key !== '/' || event.ctrlKey || event.metaKey || event.altKey) return
  if (event.target.closest?.('input, textarea, select, [contenteditable]')) return
  event.preventDefault()
  input.value.focus()
  input.value.select()
}

onMounted(() => window.addEventListener('keydown', onShortcut))
onUnmounted(() => window.removeEventListener('keydown', onShortcut))
</script>

<style scoped>
.settings-search {
  position: relative;
}

.settings-search input {
  width: 100%;
  padding-right: 3rem;
  background: var(--bg-card);
  font-size: 1rem;
}

.settings-search kbd,
.search-clear {
  position: absolute;
  top: 0.4rem;
  right: 0.5rem;
  display: grid;
  place-items: center;
  min-width: 2rem;
  height: 2rem;
  border-radius: 0.4rem;
  color: var(--text-secondary);
}

.settings-search kbd {
  background: var(--bg-tertiary);
  font-family: inherit;
  font-size: 0.85rem;
  pointer-events: none;
}

.search-clear {
  border: none;
  background: none;
}

.search-clear:hover {
  color: var(--text-primary);
}

.search-result {
  color: var(--text-secondary);
  font-size: 0.88rem;
}

.search-result:not(:empty) {
  padding-top: 0.5rem;
}

.visually-hidden {
  position: absolute;
  width: 1px;
  height: 1px;
  overflow: hidden;
  clip-path: inset(50%);
}

@media (hover: none) {
  .settings-search kbd {
    display: none;
  }
}
</style>
