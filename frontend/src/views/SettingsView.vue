<template>
  <div class="settings-view">
    <h1>Settings</h1>

    <SettingsNav :groups="groups" :active-id="activeGroupId" @select="selectGroup" />

    <div class="settings-content">
      <SettingsStatus :status="loadStatus" />

      <section v-for="group in groups" v-show="group.id === activeGroupId" :key="group.id" :aria-labelledby="`group-${group.id}`">
        <h2 :id="`group-${group.id}`">{{ group.title }}</h2>

        <SettingsAccountSharing v-if="group.id === 'account'" :account="account" />
        <SettingsSearch v-else-if="group.id === 'search'" :prefs="prefs" :auto-tag="autoTag" />
        <template v-else-if="group.id === 'uploads'">
          <SettingsExtensionDefaults :prefs="prefs" />
          <SettingsVideoDownloads :ytdlp="ytdlp" :server="server" />
        </template>
        <template v-else-if="group.id === 'ai'">
          <SettingsAiStart :runtime="runtime" :auto-tag="autoTag" :models="models" />
          <SettingsBulkJob :bulk="bulk" :auto-tag="autoTag" />
          <template v-if="autoTagSettings.enabled">
            <SettingsAiModels :auto-tag="autoTag" :models="models" />
            <SettingsAiTuning :auto-tag="autoTag" />
            <SettingsAiDescriptions :auto-tag="autoTag" :models="models" />
            <SettingsAiCompute :auto-tag="autoTag" />
          </template>
          <SettingsAiProfiles :ai-models="aiModels" />
        </template>
        <template v-else-if="group.id === 'server'">
          <SettingsUpdates :runtime="runtime" />
          <SettingsServer :server="server" />
          <SettingsAbout :runtime="runtime" :server="server" />
        </template>
      </section>

      <SettingsSaveBar v-if="authStore.isAdmin" :auto-tag="autoTag" />
    </div>

    <SettingsPreviewModal :bulk="bulk" />
  </div>
</template>

<script setup>
import { onMounted, provide } from 'vue'
import { storeToRefs } from 'pinia'
import api from '../api/client'
import SettingsAbout from '../components/settings/SettingsAbout.vue'
import SettingsAccountSharing from '../components/settings/SettingsAccountSharing.vue'
import SettingsAiCompute from '../components/settings/SettingsAiCompute.vue'
import SettingsAiDescriptions from '../components/settings/SettingsAiDescriptions.vue'
import SettingsAiModels from '../components/settings/SettingsAiModels.vue'
import SettingsAiProfiles from '../components/settings/SettingsAiProfiles.vue'
import SettingsAiStart from '../components/settings/SettingsAiStart.vue'
import SettingsAiTuning from '../components/settings/SettingsAiTuning.vue'
import SettingsBulkJob from '../components/settings/SettingsBulkJob.vue'
import SettingsExtensionDefaults from '../components/settings/SettingsExtensionDefaults.vue'
import SettingsNav from '../components/settings/SettingsNav.vue'
import SettingsPreviewModal from '../components/settings/SettingsPreviewModal.vue'
import SettingsSaveBar from '../components/settings/SettingsSaveBar.vue'
import SettingsSearch from '../components/settings/SettingsSearch.vue'
import SettingsServer from '../components/settings/SettingsServer.vue'
import SettingsStatus from '../components/settings/SettingsStatus.vue'
import SettingsUpdates from '../components/settings/SettingsUpdates.vue'
import SettingsVideoDownloads from '../components/settings/SettingsVideoDownloads.vue'
import { SETTINGS_GROUPS as groups } from '../components/settings/settingsIndex'
import { useSettingsAccount } from '../composables/useSettingsAccount'
import { useSettingsAiModels } from '../composables/useSettingsAiModels'
import { useSettingsAutoTag } from '../composables/useSettingsAutoTag'
import { useSettingsBulkJob } from '../composables/useSettingsBulkJob'
import { settingsLayoutKey, useSettingsLayout } from '../composables/useSettingsLayout'
import { useSettingsModels } from '../composables/useSettingsModels'
import { useSettingsPreferences } from '../composables/useSettingsPreferences'
import { useSettingsRuntime } from '../composables/useSettingsRuntime'
import { useSettingsServer } from '../composables/useSettingsServer'
import { useSettingsYtdlp } from '../composables/useSettingsYtdlp'
import { useAuthStore } from '../stores/auth'

const authStore = useAuthStore()
const { isAdmin } = storeToRefs(authStore)

const layout = useSettingsLayout()
provide(settingsLayoutKey, layout)
const { activeGroupId, selectGroup } = layout

const prefs = useSettingsPreferences()
const server = useSettingsServer()
const ytdlp = useSettingsYtdlp({ server })
const autoTag = useSettingsAutoTag()
const runtime = useSettingsRuntime({ autoTag })
const models = useSettingsModels({ autoTag, runtime })
const aiModels = useSettingsAiModels({ autoTag, models })
const bulk = useSettingsBulkJob({ autoTag, models, isAdmin })
const account = useSettingsAccount()

const { loadSearchPredictionSetting, loadExtensionSettings } = prefs
const { loadStatus, loadSettings } = server
const { refreshYtdlpStatus } = ytdlp
const { autoTagSettings, autoTagStatus, adoptAutoTagSettings, modelCatalog, modelDownloadJob } = autoTag
const { loadRuntimeStatus, loadUpdateStatus } = runtime
const { modelDownloadRunning, startModelDownloadPolling } = models
const { loadAiModelDefaults, hydrateAiModelDefaults } = aiModels
const { autoTagJob, autoTagJobRunning, startAutoTagPolling } = bulk
const { loadAccountSharing } = account

onMounted(async () => {
  loadSearchPredictionSetting()
  await Promise.all([loadSettings(), loadExtensionSettings(), loadAutoTags(), refreshYtdlpStatus(), loadRuntimeStatus(), loadUpdateStatus(true)])
  await loadAiModelDefaults()
  await loadAccountSharing()
})

async function loadAutoTags() {
  try {
    const [settingsResult, statusResult, currentJob, modelsResult] = await Promise.all([
      api.getAutoTagSettings(),
      api.getAutoTagStatus(),
      api.getCurrentAutoTagJob(),
      api.getAutoTagModels(),
    ])
    adoptAutoTagSettings(settingsResult)
    autoTagStatus.value = statusResult
    autoTagJob.value = currentJob
    modelCatalog.value = modelsResult.models || []
    modelDownloadJob.value = modelsResult.downloadJob
    hydrateAiModelDefaults()
    if (autoTagJobRunning.value) startAutoTagPolling()
    if (modelDownloadRunning.value) startModelDownloadPolling()
  } catch (e) {
    loadStatus.value = { show: true, success: false, message: 'Could not load the AI settings: ' + e.message + '. Reload the page to try again.' }
  }
}
</script>

<style src="../components/settings/settingsForms.css"></style>

<style scoped>
.settings-view {
  display: grid;
  grid-template-columns: 13rem minmax(0, 46rem);
  gap: 1.25rem 2.5rem;
  justify-content: center;
  align-items: start;
}

h1 {
  grid-column: 1 / -1;
}

.settings-nav {
  position: sticky;
  top: calc(60px + 1.5rem);
}

h2 {
  margin-bottom: 1rem;
}

@media (max-width: 860px) {
  .settings-view {
    grid-template-columns: minmax(0, 46rem);
    gap: 1rem;
  }

  .settings-nav {
    position: static;
  }
}
</style>
