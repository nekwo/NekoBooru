<template>
  <li v-if="boorus.length" class="unanswered" @mousedown.prevent>
    {{ names }} did not answer, so {{ boorus.length > 1 ? 'their' : 'its' }} tags are missing here.
  </li>
</template>

<script setup>
import { computed } from 'vue'

// The last line of a list of suggestions, when a booru that was asked is silent.
const props = defineProps({ boorus: { type: Array, required: true } })

const NAMES = { danbooru: 'Danbooru', gelbooru: 'Gelbooru' }
const names = computed(() => props.boorus.map((name) => NAMES[name] || name).join(' and '))
</script>

<style scoped>
/* Twice, as the lists style their rows too. */
li.unanswered.unanswered,
li.unanswered.unanswered:hover {
  background: none;
  color: var(--text-secondary);
  font-size: 0.75rem;
  cursor: default;
}
</style>
