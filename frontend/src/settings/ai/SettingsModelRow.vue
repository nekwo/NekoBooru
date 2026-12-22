<template>
  <li class="model-row">
    <div class="model-pick">
      <slot :pick="{ id: pickId, 'aria-describedby': `${pickId}-text` }" />
    </div>
    <div class="model-main">
      <label class="model-name" :for="pickId">{{ model.name }}</label>
      <p :id="`${pickId}-text`" class="settings-note">
        {{ description }}
        Download: {{ model.downloadSize || 'unknown' }}. Graphics memory: {{ model.vramRequirement || 'unknown' }}.
      </p>
      <p class="model-states">
        <span class="settings-state" :class="model.downloaded ? 'is-ok' : 'is-missing'">
          {{ model.downloaded ? 'Downloaded' : 'Not downloaded' }}
        </span>
        <span v-if="model.loaded" class="settings-state is-ok">Loaded in memory</span>
        <span v-if="!model.runtimeAvailable" class="settings-state is-bad">Its AI software is missing</span>
      </p>
      <div v-if="download" class="settings-progress">
        <p>
          {{ modelDownloadStateLabel(model.id) }} {{ modelProgressPercent(model.id) }}%
          <template v-if="download.current">{{ download.current }}</template>
          <template v-if="modelDownloadBytes(model.id)"> ({{ modelDownloadBytes(model.id) }})</template>
        </p>
        <progress max="100" :value="modelProgressPercent(model.id)" :aria-label="`${model.name} download`"></progress>
        <p v-if="download.error" class="settings-state is-bad">{{ download.error }}</p>
      </div>
      <details class="settings-details">
        <summary>Technical details</summary>
        <p class="settings-note">{{ model.purpose }}. Hugging Face: <code>{{ model.repoId }}</code></p>
        <p v-if="model.providers?.length" class="settings-note">Runs with {{ model.providers.join(', ') }}</p>
      </details>
    </div>
    <div class="model-actions">
      <button
        v-if="!model.downloaded || modelDownloadActiveFor(model.id)"
        type="button"
        class="btn btn-sm"
        :class="modelDownloadRunningFor(model.id) ? 'btn-danger' : 'btn-secondary'"
        :aria-label="`${modelDownloadButtonLabel(model)}: ${model.name}`"
        :disabled="modelDownloadCancelling || modelDownloadQueuedFor(model.id)"
        @click="modelDownloadRunningFor(model.id) ? cancelModelDownload() : downloadAutoTagModelById(model.id)"
      >
        {{ modelDownloadButtonLabel(model) }}
      </button>
      <template v-else>
        <button
          type="button"
          class="btn btn-secondary btn-sm"
          :aria-label="`${modelLoadButtonLabel(model)}: ${model.name}`"
          :disabled="!model.runtimeAvailable || modelMemoryBusy || modelLoadQueuedFor(model.id)"
          @click="model.loaded ? unloadAutoTagModelById(model.id) : loadAutoTagModelById(model.id)"
        >
          {{ modelLoadButtonLabel(model) }}
        </button>
        <button
          type="button"
          class="btn btn-danger btn-sm"
          :aria-label="`Delete files: ${model.name}`"
          :disabled="modelDeleteBusy"
          @click="deleteAutoTagModelById(model.id)"
        >
          Delete files
        </button>
      </template>
    </div>
  </li>
</template>

<script setup>
import { computed } from 'vue'

const props = defineProps({
  model: { type: Object, required: true },
  // What the model adds, in one sentence.
  description: { type: String, default: '' },
  // The object returned by useSettingsModels().
  models: { type: Object, required: true },
})

const {
  modelMemoryBusy,
  modelDeleteBusy,
  modelDownloadCancelling,
  downloadAutoTagModelById,
  loadAutoTagModelById,
  unloadAutoTagModelById,
  deleteAutoTagModelById,
  cancelModelDownload,
  modelDownloadState,
  modelDownloadActiveFor,
  modelDownloadRunningFor,
  modelDownloadQueuedFor,
  modelDownloadButtonLabel,
  modelLoadQueuedFor,
  modelLoadButtonLabel,
  modelProgressPercent,
  modelDownloadStateLabel,
  modelDownloadBytes,
} = props.models

const pickId = `model-${props.model.id}`
const download = computed(() => modelDownloadState(props.model.id))
</script>

<style scoped>
.model-row {
  display: grid;
  grid-template-columns: 1.15rem minmax(0, 1fr) auto;
  gap: 0.35rem 0.85rem;
  padding: 0.85rem 0;
}

.model-row + .model-row {
  border-top: 1px solid var(--border);
}

.model-name {
  font-weight: 600;
  cursor: pointer;
}

.model-states {
  display: flex;
  flex-wrap: wrap;
  gap: 0.25rem 1rem;
}

.model-actions {
  display: flex;
  flex-wrap: wrap;
  align-items: flex-start;
  align-content: flex-start;
  gap: 0.4rem;
}

@media (max-width: 600px) {
  .model-row {
    grid-template-columns: 1.15rem minmax(0, 1fr);
  }

  .model-actions {
    grid-column: 2;
  }
}
</style>
