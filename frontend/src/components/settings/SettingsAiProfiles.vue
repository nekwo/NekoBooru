<template>
  <SettingsSection id="ai-profiles">
    <SettingItem id="ai-profiles" kind="group">
      <fieldset v-for="profile in aiDefaultProfiles" :key="profile.id" class="profile">
        <legend>{{ profile.name }}</legend>
        <p class="settings-note">{{ profile.description }} {{ aiDefaultModelSummary(profile.id) }}.</p>
        <div class="profile-models">
          <label v-for="model in aiDefaultModels" :key="model.key">
            <input
              type="checkbox"
              v-model="aiModelProfileDefaults[profile.id][model.key]"
              @change="aiModelDefaultsPersisted = true"
            />
            <span>
              <strong>{{ model.name }}</strong>
              <small>{{ profileModelDescription(profile.id, model) }}</small>
            </span>
          </label>
        </div>
      </fieldset>
      <SettingsSaveRow
        label="Save tagging styles"
        :busy="savingAiModelDefaults"
        :dirty="aiModelDefaultsDirty"
        :status="aiModelDefaultsStatus"
        @save="saveAiModelDefaults"
      />
    </SettingItem>
  </SettingsSection>
</template>

<script setup>
import SettingItem from './SettingItem.vue'
import SettingsSaveRow from './SettingsSaveRow.vue'
import SettingsSection from './SettingsSection.vue'
import { profileModelDescription } from '../../composables/useSettingsAiModels'

const props = defineProps({
  // The object returned by useSettingsAiModels().
  aiModels: {
    type: Object,
    required: true,
  },
})

const {
  aiModelProfileDefaults,
  aiModelDefaultsPersisted,
  aiModelDefaultsDirty,
  savingAiModelDefaults,
  aiModelDefaultsStatus,
  saveAiModelDefaults,
  aiDefaultModels,
  aiDefaultProfiles,
  aiDefaultModelSummary,
} = props.aiModels
</script>

<style scoped>
.profile {
  padding: 1rem 0 0;
  border: none;
}

.profile + .profile {
  margin-top: 1.25rem;
  border-top: 1px solid var(--border);
}

.profile legend {
  float: left;
  width: 100%;
  font-weight: 600;
}

.profile-models {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(15rem, 1fr));
  gap: 0.85rem 1.5rem;
  margin-top: 0.75rem;
}

.profile-models label {
  display: grid;
  grid-template-columns: 1.15rem minmax(0, 1fr);
  gap: 0.6rem;
  cursor: pointer;
}

.profile-models strong,
.profile-models small {
  display: block;
}

.profile-models strong {
  font-size: 0.9rem;
  font-weight: 500;
}

.profile-models small {
  color: var(--text-secondary);
  font-size: 0.82rem;
  line-height: 1.4;
}
</style>
