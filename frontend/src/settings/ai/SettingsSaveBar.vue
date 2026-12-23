<template>
  <div v-if="autoTagDirty || savingAutoTags || failed" class="save-bar" role="region" aria-label="Unsaved AI settings">
    <SettingsStatus v-if="failed" :status="autoTagSaveStatus" />
    <span v-else>You changed AI settings. They are not saved yet.</span>
    <div class="save-bar-actions">
      <button type="button" class="btn btn-secondary" :disabled="savingAutoTags" @click="discardAutoTagChanges">Discard</button>
      <button type="button" class="btn" :disabled="savingAutoTags" @click="saveAutoTagSettings">
        {{ savingAutoTags ? 'Saving...' : 'Save AI settings' }}
      </button>
    </div>
  </div>
  <div v-else-if="autoTagSaveStatus" class="save-bar">
    <SettingsStatus :status="autoTagSaveStatus" />
  </div>
</template>

<script setup>
import { computed, onUnmounted, watch } from 'vue'
import { SettingsStatus, reportUnsaved } from '../parts'

const props = defineProps({
  // The object returned by useSettingsAutoTag().
  autoTag: { type: Object, required: true },
})

const { autoTagDirty, savingAutoTags, autoTagSaveStatus, saveAutoTagSettings, discardAutoTagChanges } = props.autoTag

reportUnsaved(() => autoTagDirty.value && !savingAutoTags.value)

const failed = computed(() => autoTagSaveStatus.value?.success === false)

// "Saved" stays long enough to read, then the bar leaves.
let hideTimer = null
watch(autoTagSaveStatus, (status) => {
  clearTimeout(hideTimer)
  if (status?.success) hideTimer = setTimeout(() => { autoTagSaveStatus.value = null }, 4000)
})
onUnmounted(() => clearTimeout(hideTimer))
</script>

<style scoped>
.save-bar {
  position: sticky;
  bottom: 1rem;
  z-index: 20;
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 0.6rem 1rem;
  padding: 0.75rem 1rem;
  background: var(--bg-card);
  border: 1px solid var(--accent);
  border-radius: 0.75rem;
  box-shadow: 0 6px 24px var(--shadow-lg);
  font-size: 0.92rem;
}

.save-bar-actions {
  display: flex;
  gap: 0.5rem;
}
</style>
