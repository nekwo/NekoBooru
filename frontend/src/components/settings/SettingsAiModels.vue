<template>
  <SettingsSection id="ai-models">
    <SettingItem id="ai-model-list" kind="group" :status="modelStatusMessage">
      <ul class="model-list">
        <SettingsModelRow
          v-for="model in nonSemanticModels"
          :key="model.id"
          :model="model"
          :models="models"
          :description="modelPipelineDescription(model.id)"
          v-slot="{ pick }"
        >
          <input v-bind="pick" type="checkbox" v-model="autoTagSettings[modelSettingKey(model.id)]" />
        </SettingsModelRow>
      </ul>
      <div v-if="modelDownloadJob" class="settings-progress">
        <p><strong>{{ downloadJobTitle }}</strong> ({{ downloadJobCounts }})</p>
        <progress max="100" :value="downloadJobProgress" aria-label="All model downloads"></progress>
        <p class="settings-note">{{ downloadJobDetail }}</p>
      </div>
      <div class="settings-inline">
        <button v-if="modelDownloadRunning" type="button" class="btn btn-danger" :disabled="modelDownloadCancelling" @click="cancelModelDownload">
          {{ modelDownloadCancelling ? 'Cancelling...' : 'Cancel downloads' }}
        </button>
        <button v-else type="button" class="btn btn-secondary" @click="downloadAllAutoTagModels">Download all models</button>
        <button type="button" class="btn btn-secondary" @click="refreshAutoTagStatus">Check again</button>
      </div>
    </SettingItem>

    <SettingItem id="hugging-face-token" kind="group" v-slot="{ control }">
      <p class="settings-state" :class="autoTagStatus.huggingFaceTokenConfigured ? 'is-ok' : 'is-missing'">
        {{ autoTagStatus.huggingFaceTokenConfigured ? 'Saved' : 'Not set up' }}
      </p>
      <div class="settings-inline">
        <input v-bind="control" v-model="huggingFaceToken" type="password" placeholder="Paste a token" aria-label="Hugging Face token" autocomplete="off" />
        <button type="button" class="btn btn-secondary" :disabled="savingToken || !huggingFaceToken.trim()" @click="saveHuggingFaceToken">
          {{ savingToken ? 'Saving...' : 'Save token' }}
        </button>
        <button
          v-if="autoTagStatus.huggingFaceTokenConfigured"
          type="button"
          class="btn btn-danger"
          :disabled="savingToken"
          @click="deleteHuggingFaceToken"
        >Forget</button>
      </div>
    </SettingItem>
  </SettingsSection>
</template>

<script setup>
import SettingItem from './SettingItem.vue'
import SettingsModelRow from './SettingsModelRow.vue'
import SettingsSection from './SettingsSection.vue'
import { modelPipelineDescription, modelSettingKey } from '../../composables/useSettingsAiModels'

const props = defineProps({
  // The object returned by useSettingsAutoTag().
  autoTag: {
    type: Object,
    required: true,
  },
  // The object returned by useSettingsModels().
  models: {
    type: Object,
    required: true,
  },
})

const {
  autoTagSettings,
  autoTagStatus,
  huggingFaceToken,
  savingToken,
  modelDownloadJob,
  modelStatusMessage,
  refreshAutoTagStatus,
  saveHuggingFaceToken,
  deleteHuggingFaceToken,
} = props.autoTag

const {
  modelDownloadRunning,
  modelDownloadCancelling,
  downloadJobProgress,
  downloadJobTitle,
  downloadJobCounts,
  downloadJobDetail,
  nonSemanticModels,
  downloadAllAutoTagModels,
  cancelModelDownload,
} = props.models
</script>

<style scoped>
.model-list {
  list-style: none;
}
</style>
