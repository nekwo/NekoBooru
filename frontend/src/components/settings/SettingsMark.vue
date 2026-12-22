<template>
  <template v-for="(part, index) in parts" :key="index"><mark v-if="part.hit">{{ part.text }}</mark><template v-else>{{ part.text }}</template></template>
</template>

<script setup>
import { computed } from 'vue'
import { wordMatches } from '../../composables/useSettingsSearch'

const props = defineProps({
  text: { type: String, default: '' },
  // The search terms to mark; empty when nobody is searching.
  terms: { type: Array, default: () => [] },
})

const parts = computed(() => props.text.split(/([\p{L}\p{N}]+)/u).filter(Boolean).map((text) => ({
  text,
  hit: props.terms.some((term) => wordMatches(text.toLowerCase(), term)),
})))
</script>

<style scoped>
mark {
  padding: 0 0.1em;
  border-radius: 0.2em;
  background: color-mix(in srgb, var(--warning) 45%, transparent);
  color: var(--text-primary);
}
</style>
