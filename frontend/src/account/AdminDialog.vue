<template>
  <div class="modal-overlay" @click.self="close" @keydown.esc="close">
    <form ref="dialog" class="modal" role="dialog" aria-modal="true" :aria-label="title" tabindex="-1" @submit.prevent="$emit('confirm')">
      <h2>{{ title }}</h2>
      <div class="dialog-body"><slot /></div>
      <p v-if="error" class="dialog-error" role="alert">{{ error }}</p>
      <div class="modal-actions">
        <button type="button" class="btn btn-secondary" :disabled="busy" @click="close">Cancel</button>
        <button type="submit" class="btn" :class="{ 'btn-danger': danger }" :disabled="disabled || busy">
          {{ busy ? 'One moment…' : action }}
        </button>
      </div>
    </form>
  </div>
</template>

<script setup>
import { onBeforeUnmount, onMounted, ref } from 'vue'

const props = defineProps({
  title: { type: String, required: true },
  // What the button that does it says.
  action: { type: String, required: true },
  danger: { type: Boolean, default: false },
  busy: { type: Boolean, default: false },
  disabled: { type: Boolean, default: false },
  error: { type: String, default: '' },
})
const emit = defineEmits(['close', 'confirm'])

const dialog = ref(null)
const cameFrom = document.activeElement

function close() {
  if (!props.busy) emit('close')
}

onMounted(() => (dialog.value.querySelector('input') || dialog.value).focus())
onBeforeUnmount(() => cameFrom?.focus?.())
</script>

<style scoped src="../ui/modal.css"></style>

<style scoped>
.dialog-body {
  display: grid;
  gap: 0.85rem;
}

.dialog-error {
  margin-top: 0.85rem;
  color: var(--coral);
}
</style>
