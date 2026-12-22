<template>
  <SettingsSection id="ai-changes">
    <SettingItem v-for="[id, key] in SWITCHES" :id="id" :key="id" v-slot="{ control }">
      <input v-bind="control" type="checkbox" v-model="autoTagSettings[key]" />
    </SettingItem>
  </SettingsSection>

  <SettingsSection id="ai-accuracy">
    <SettingItem v-for="[id, key, min, max, step] in NUMBERS" :id="id" :key="id" kind="field" v-slot="{ control }">
      <input
        v-bind="control"
        type="number"
        :min="min"
        :max="max"
        :step="step || 1"
        v-model.number="autoTagSettings[key]"
        :disabled="key.startsWith('inheritSimilar') && !autoTagSettings.inheritSimilarTags"
      />
    </SettingItem>
  </SettingsSection>
</template>

<script setup>
import SettingItem from './SettingItem.vue'
import SettingsSection from './SettingsSection.vue'

const props = defineProps({
  // The object returned by useSettingsAutoTag().
  autoTag: {
    type: Object,
    required: true,
  },
})

const SWITCHES = [
  ['ai-images', 'tagImages'],
  ['ai-videos', 'tagVideos'],
  ['ai-safety', 'applySafety'],
  ['ai-similar', 'inheritSimilarTags'],
  ['ai-series', 'booruLookupEnabled'],
]

// The limits validate_options() enforces on the server.
const NUMBERS = [
  ['ai-threshold-general', 'generalThreshold', 0, 1, 0.01],
  ['ai-threshold-character', 'characterThreshold', 0, 1, 0.01],
  ['ai-threshold-sketchy', 'sketchyThreshold', 0, 1, 0.01],
  ['ai-threshold-unsafe', 'unsafeThreshold', 0, 1, 0.01],
  ['ai-max-tags', 'maxTags', 1, 200],
  ['ai-light-cutoff', 'lightlyTaggedMaxTags', 0, 50],
  ['ai-video-frames', 'videoMaxFrames', 1, 8],
  ['ai-similar-distance', 'inheritSimilarMaxDistance', 0, 64],
  ['ai-similar-min-tags', 'inheritSimilarMinTags', 0, 50],
]

const { autoTagSettings } = props.autoTag
</script>
