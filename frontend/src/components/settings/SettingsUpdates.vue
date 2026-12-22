<template>
  <SettingsSection id="updates">
    <SettingItem id="update-check" kind="group">
      <p class="settings-state" :class="{ 'is-new': check.available, 'is-ok': check.latestVersion && !check.available }">
        {{ versionSummary }}
      </p>
      <p v-if="check.message && !check.latestVersion" class="settings-note">{{ check.message }}</p>
      <p v-if="installer" class="settings-note">Windows installer: {{ installer.name }} ({{ formatBytes(installer.size) }})</p>
      <div class="settings-inline">
        <button type="button" class="btn btn-secondary" :disabled="updateBusy || updateSettings.channel === 'off'" @click="checkForUpdates">
          {{ updateBusy ? 'Checking...' : 'Check now' }}
        </button>
        <a v-if="check.htmlUrl" :href="check.htmlUrl" target="_blank" rel="noreferrer">Release notes and download</a>
      </div>
    </SettingItem>

    <SettingItem id="update-auto" v-slot="{ control }">
      <input v-bind="control" type="checkbox" v-model="updateSettings.autoCheck" />
    </SettingItem>

    <SettingItem id="update-channel" kind="field" v-slot="{ control }">
      <select v-bind="control" v-model="updateSettings.channel">
        <option value="stable">Stable releases</option>
        <option value="prerelease">Prereleases</option>
        <option value="off">None, turn checking off</option>
      </select>
    </SettingItem>

    <SettingItem id="update-source" kind="field">
      <template #default="{ control }">
        <div class="settings-pair">
          <input v-bind="control" v-model="updateSettings.owner" type="text" placeholder="m0nnnna" aria-label="GitHub owner" />
          <span aria-hidden="true">/</span>
          <input v-model="updateSettings.repo" type="text" placeholder="NekoBooru" aria-label="GitHub repository" />
        </div>
      </template>
    </SettingItem>

    <SettingsSaveRow
      label="Save update settings"
      :disabled="updateBusy"
      :dirty="updateDirty"
      :status="updateMessage"
      @save="saveUpdateSettings"
    />

    <SettingItem id="restart" kind="group" class="restart" :status="restartMessage">
      <p v-if="runtimeStatus.restart && !restartMessage.show" class="settings-note">{{ runtimeStatus.restart.message }}</p>
      <div class="settings-inline">
        <button
          type="button"
          class="btn btn-danger"
          :disabled="restartBusy || !runtimeStatus.restart?.available"
          @click="restartNekoBooru"
        >
          {{ restartBusy ? 'Restarting...' : 'Restart NekoBooru' }}
        </button>
      </div>
    </SettingItem>
  </SettingsSection>
</template>

<script setup>
import { computed } from 'vue'
import SettingItem from './SettingItem.vue'
import SettingsSaveRow from './SettingsSaveRow.vue'
import SettingsSection from './SettingsSection.vue'
import { formatBytes } from '../../composables/useSettingsModels'

const props = defineProps({
  // The object returned by useSettingsRuntime().
  runtime: {
    type: Object,
    required: true,
  },
})

const {
  runtimeStatus,
  updateStatus,
  updateSettings,
  updateDirty,
  updateBusy,
  updateMessage,
  restartBusy,
  restartMessage,
  saveUpdateSettings,
  checkForUpdates,
  restartNekoBooru,
} = props.runtime

const check = computed(() => updateStatus.value.lastCheck || {})
const installer = computed(() => check.value.assets?.windowsInstaller || null)
const versionSummary = computed(() => {
  const current = `Version ${updateStatus.value.currentVersion || runtimeStatus.value.app?.version || 'unknown'}`
  if (check.value.available) return `${current}. Version ${check.value.latestVersion} is available.`
  if (check.value.latestVersion) return `${current}. The newest release is ${check.value.latestVersion}.`
  return `${current}. Not checked for updates yet.`
})
</script>

<style scoped>
.restart {
  margin-top: 1.25rem;
}
</style>
