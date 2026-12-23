<template>
  <div class="save-row">
    <button type="button" class="btn" :class="{ 'btn-secondary': !dirty }" :disabled="busy || disabled" @click="$emit('save')">
      {{ busy ? 'Saving...' : label }}
    </button>
    <slot />
    <span v-if="dirty && !busy" class="save-row-unsaved">Not saved yet</span>
    <SettingsStatus v-else :status="status" />
  </div>
</template>

<script setup>
import SettingsStatus from './SettingsStatus.vue'
import { reportUnsaved } from './unsaved.js'

const props = defineProps({
  label: { type: String, required: true },
  busy: { type: Boolean, default: false },
  dirty: { type: Boolean, default: false },
  disabled: { type: Boolean, default: false },
  status: { type: Object, default: null },
})
defineEmits(['save'])

reportUnsaved(() => props.dirty && !props.busy)
</script>

<style scoped>
.save-row {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 0.6rem;
  padding-top: 1rem;
}

.save-row-unsaved {
  color: var(--settings-warn);
  font-size: 0.88rem;
  font-weight: 600;
}
</style>
