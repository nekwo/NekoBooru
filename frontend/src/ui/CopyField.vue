<template>
  <div class="copy-field">
    <input ref="input" :value="value" :aria-label="label" readonly @focus="input.select()" />
    <button type="button" class="btn btn-secondary" @click="copy">{{ copied ? 'Copied' : 'Copy' }}</button>
    <slot />
  </div>
</template>

<script setup>
import { ref, watch } from 'vue'

// Something to take along, such as an address.
const props = defineProps({
  value: { type: String, required: true },
  label: { type: String, required: true },
})

const input = ref(null)
const copied = ref(false)
watch(() => props.value, () => { copied.value = false })

async function copy() {
  input.value.select()
  try {
    // Over plain http browsers have only the old way, which copies what is selected.
    if (navigator.clipboard) await navigator.clipboard.writeText(props.value)
    copied.value = Boolean(navigator.clipboard) || document.execCommand('copy')
  } catch { // It stays selected, to be copied by hand.
    copied.value = false
  }
}
</script>

<style scoped>
.copy-field {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 0.6rem;
}

.copy-field input {
  flex: 1 1 14rem;
  min-width: 0;
}
</style>
