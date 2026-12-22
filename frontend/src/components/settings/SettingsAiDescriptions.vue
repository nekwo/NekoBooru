<template>
  <SettingsSection id="ai-descriptions">
    <SettingItem id="qwen-enabled" v-slot="{ control }">
      <input v-bind="control" type="checkbox" v-model="autoTagSettings.qwenEnabled" />
    </SettingItem>

    <SettingItem v-if="semanticModels.length" id="qwen-model" kind="group" :status="modelStatusMessage">
      <ul class="model-list" role="radiogroup" aria-label="Qwen version">
        <SettingsModelRow
          v-for="model in semanticModels"
          :key="model.id"
          :model="model"
          :models="models"
          :description="semanticBackendDescription(model)"
          v-slot="{ pick }"
        >
          <input v-bind="pick" type="radio" name="qwen-version" :value="model.id" v-model="autoTagSettings.semanticModelId" />
        </SettingsModelRow>
      </ul>
    </SettingItem>

    <SettingItem id="qwen-save-analysis" v-slot="{ control }">
      <input v-bind="control" type="checkbox" v-model="autoTagSettings.saveSemanticAnalysis" />
    </SettingItem>
    <SettingItem id="qwen-video" v-slot="{ control }">
      <input v-bind="control" type="checkbox" v-model="autoTagSettings.qwenVideoUseFps" />
    </SettingItem>
    <SettingItem id="qwen-video-cap" kind="field" v-slot="{ control }">
      <input v-bind="control" type="number" min="1" max="64" v-model.number="autoTagSettings.qwenVideoMaxFrames" :disabled="!autoTagSettings.qwenVideoUseFps" />
    </SettingItem>
    <SettingItem id="qwen-custom-prompt" v-slot="{ control }">
      <input v-bind="control" type="checkbox" v-model="autoTagSettings.semanticPromptEnabled" />
    </SettingItem>
    <SettingItem id="qwen-prompt" kind="group" :status="promptStatus" v-slot="{ control }">
      <textarea
        v-bind="control"
        v-model="autoTagSettings.semanticPrompt"
        class="prompt"
        rows="12"
        maxlength="4000"
        spellcheck="true"
        :disabled="autoTagSettings.semanticPromptEnabled === false"
        aria-label="Instructions for Qwen"
      ></textarea>
      <div class="settings-inline">
        <button type="button" class="btn btn-secondary" @click="resetSemanticPrompt">Restore the built-in instructions</button>
      </div>
    </SettingItem>
  </SettingsSection>
</template>

<script setup>
import SettingItem from './SettingItem.vue'
import SettingsModelRow from './SettingsModelRow.vue'
import SettingsSection from './SettingsSection.vue'
import { semanticBackendDescription } from '../../composables/useSettingsAiModels'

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

const { autoTagSettings, modelStatusMessage, promptStatus, resetSemanticPrompt } = props.autoTag
const { semanticModels } = props.models
</script>

<style scoped>
.model-list {
  list-style: none;
}

.prompt {
  min-height: 14rem;
  resize: vertical;
  line-height: 1.5;
}

.prompt:disabled {
  opacity: 0.6;
}
</style>
