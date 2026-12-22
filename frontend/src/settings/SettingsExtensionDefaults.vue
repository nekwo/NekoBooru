<template>
  <SettingsSection id="extension">
    <SettingItem v-for="[id, key] in OPTIONS" :id="id" :key="id" v-slot="{ control }">
      <input v-bind="control" type="checkbox" v-model="extensionSettings[key]" />
    </SettingItem>
    <SettingsSaveRow
      label="Save extension defaults"
      :busy="savingExtension"
      :dirty="extensionDirty"
      :status="extensionStatus"
      @save="saveExtensionSettings"
    />
  </SettingsSection>
</template>

<script setup>
import SettingItem from './SettingItem.vue'
import SettingsSaveRow from './SettingsSaveRow.vue'
import SettingsSection from './SettingsSection.vue'

const props = defineProps({
  // The object returned by useSettingsPreferences().
  prefs: {
    type: Object,
    required: true,
  },
})

const OPTIONS = [
  ['extension-post-id', 'saveTweetTag'],
  ['extension-username', 'saveTweetUsername'],
  ['extension-page-url', 'saveSourcePageUrl'],
  ['extension-media-url', 'saveMediaUrl'],
  ['extension-analysis', 'saveSemanticAnalysis'],
]

const { extensionSettings, extensionDirty, savingExtension, extensionStatus, saveExtensionSettings } = props.prefs
</script>
