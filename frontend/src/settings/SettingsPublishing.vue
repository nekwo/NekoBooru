<template>
  <SettingsSection id="publishing">
    <div v-if="state === 'failed'" class="settings-inline">
      <p class="settings-note" role="alert">Could not load this.</p>
      <button type="button" class="btn btn-secondary btn-sm" @click="load">Try again</button>
    </div>
    <SettingItem id="publishing-allowed" :status="status" v-slot="{ control }">
      <input v-bind="control" type="checkbox" :checked="enabled" :disabled="state !== 'ready' || saving" @change="change" />
    </SettingItem>
  </SettingsSection>
</template>

<script setup>
import { onMounted } from 'vue'
import { SettingItem, SettingsSection } from './parts'
import { useSettingsPublishing } from './useSettingsPublishing.js'

const { state, enabled, saving, status, load, set } = useSettingsPublishing()

async function change({ target }) {
  target.checked = await set(target.checked)
}

onMounted(load)
</script>
