<template>
  <div class="settings-view">
    <h1>Settings</h1>

    <SettingsSearchBox v-model="query" class="settings-search" :summary="searchSummary" />

    <SettingsNav
      :groups="[ALL_SETTINGS, ...groups]"
      :active-id="searching ? ALL_SETTINGS.id : activeGroupId"
      :counts="searching ? counts : null"
      @select="openGroup"
    />

    <div ref="content" class="settings-content">
      <SettingsStatus :status="loadStatus" />

      <div v-if="searching && !results.shown.size" class="search-empty">
        <p><strong>No setting matches “{{ query.trim() }}”.</strong></p>
        <p>
          Try one everyday word, such as
          {{ isAdmin ? 'folder, cookies, port or graphics card' : 'token, sharing or username' }}.
          <template v-if="!isAdmin">Some settings are only there for admins.</template>
        </p>
        <button type="button" class="btn btn-secondary" @click="openGroup(ALL_SETTINGS.id)">Show all settings</button>
      </div>

      <SettingsAllList v-if="!searching && activeGroupId === ALL_SETTINGS.id" :list="list" @open="openSetting" />

      <section
        v-for="group in groups"
        v-show="searching ? counts[group.id] : group.id === activeGroupId"
        :key="group.id"
        :aria-labelledby="`group-${group.id}`"
      >
        <h2 :id="`group-${group.id}`">{{ group.title }}</h2>

        <template v-if="group.id === 'account'">
          <SettingsAccountSharing :account="account" />
          <SettingsOwnData />
        </template>
        <template v-else-if="group.id === 'publishing'">
          <SettingsPublishing v-if="authStore.isAdmin" />
          <SettingsPublicBooru v-if="authStore.user?.mayPublish" library="mine" />
          <SettingsInvites v-if="authStore.user?.mayInvite" library="mine" />
          <SettingsPublicBooru v-if="authStore.isAdmin" library="server" />
          <SettingsInvites v-if="authStore.isAdmin && authStore.user?.mayInvite" library="server" />
          <SettingsBooruList v-if="authStore.isAdmin" @in-use="booruListInUse = true" />
        </template>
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
          <SettingsHosting v-if="authStore.isAdmin" />
          <SettingsServerLibrary v-if="authStore.isAdmin && authStore.forOthers" />
          <SettingsDeletedPosts v-if="authStore.isAdmin" />
          <SettingsUpdates :runtime="runtime" />
          <SettingsTerms v-if="authStore.isAdmin && authStore.forOthers" />
          <SettingsServer :server="server" />
          <SettingsImageCdn v-if="authStore.isAdmin" />
          <SettingsAbout :runtime="runtime" :server="server" />
        </template>
      </section>

      <SettingsSaveBar v-if="authStore.isAdmin" :auto-tag="autoTag" />
    </div>

    <SettingsPreviewModal :bulk="bulk" />
  </div>
</template>

<script setup>
import { computed, nextTick, onMounted, provide, ref } from 'vue'
import { storeToRefs } from 'pinia'
import api from '../api'
import SettingsAbout from './SettingsAbout.vue'
import SettingsAccountSharing from './SettingsAccountSharing.vue'
import {
  SettingsAiCompute,
  SettingsAiDescriptions,
  SettingsAiModels,
  SettingsAiProfiles,
  SettingsAiStart,
  SettingsAiTuning,
  SettingsBulkJob,
  SettingsPreviewModal,
  SettingsSaveBar,
  useSettingsAiModels,
  useSettingsAutoTag,
  useSettingsBulkJob,
  useSettingsModels,
} from './ai'
import SettingsAllList from './SettingsAllList.vue'
import SettingsBooruList from './SettingsBooruList.vue'
import SettingsDeletedPosts from './SettingsDeletedPosts.vue'
import SettingsExtensionDefaults from './SettingsExtensionDefaults.vue'
import SettingsHosting from './SettingsHosting.vue'
import SettingsImageCdn from './SettingsImageCdn.vue'
import SettingsInvites from './SettingsInvites.vue'
import SettingsNav from './SettingsNav.vue'
import SettingsOwnData from './SettingsOwnData.vue'
import SettingsPublicBooru from './SettingsPublicBooru.vue'
import SettingsPublishing from './SettingsPublishing.vue'
import SettingsSearch from './SettingsSearch.vue'
import {
  ALL_SETTINGS,
  SettingsSearchBox,
  SettingsStatus,
  anythingUnsaved,
  groupsFor,
  settingsLayoutKey,
  settingsSearchKey,
  useSectionLink,
  useSettingsLayout,
  useSettingsSearch,
} from './parts'
import SettingsServer from './SettingsServer.vue'
import SettingsTerms from './SettingsTerms.vue'
import SettingsServerLibrary from './SettingsServerLibrary.vue'
import SettingsUpdates from './SettingsUpdates.vue'
import SettingsVideoDownloads from './SettingsVideoDownloads.vue'
import { useSettingsAccount } from './useSettingsAccount.js'
import { useSettingsPreferences } from './useSettingsPreferences.js'
import { useSettingsRuntime } from './useSettingsRuntime.js'
import { useSettingsServer } from './useSettingsServer.js'
import { useSettingsYtdlp } from './useSettingsYtdlp.js'
import { useAuthStore } from '../account'
import { useLeaveGuard } from '../ui'

const authStore = useAuthStore()
const { isAdmin, managed } = storeToRefs(authStore)

const groups = computed(() => groupsFor(authStore))
const layout = useSettingsLayout(groups)
provide(settingsLayoutKey, layout)
const { activeGroupId, selectGroup, showSection } = layout

const prefs = useSettingsPreferences()
const server = useSettingsServer()
const ytdlp = useSettingsYtdlp({ server })
const autoTag = useSettingsAutoTag()
const runtime = useSettingsRuntime({ autoTag, isAdmin, managed })
const models = useSettingsModels({ autoTag, runtime })
const aiModels = useSettingsAiModels({ autoTag, models })
const bulk = useSettingsBulkJob({ autoTag, models, isAdmin })
const account = useSettingsAccount()

const { loadSearchPredictionSetting, loadExtensionSettings } = prefs
const { loadStatus, loadSettings } = server
const { refreshYtdlpStatus } = ytdlp
const { autoTagSettings, autoTagStatus, adoptAutoTagSettings, modelCatalog, modelDownloadJob } = autoTag
const { loadRuntimeStatus, loadUpdateStatus } = runtime
const { modelDownloadRunning, startModelDownloadPolling, nonSemanticModels, semanticModels } = models
const { loadAiModelDefaults, hydrateAiModelDefaults } = aiModels
const { autoTagJob, autoTagJobRunning, startAutoTagPolling } = bulk
const { loadAccountSharing } = account

// The list of boorus is there only where somebody uses it, which its section finds out.
const booruListInUse = ref(false)

const names = (list) => list.map((model) => model.name).join(' ')
const search = useSettingsSearch({
  account: authStore,
  hiddenSections: computed(() => (booruListInUse.value ? [] : ['booru-list'])),
  // Settings that name one of these in `needs` are on the page only while it is on.
  switches: computed(() => ({
    'ai-enabled': autoTagSettings.value.enabled === true,
    'ai-remote': autoTagSettings.value.remoteEnabled === true,
  })),
  // Model names come from the server, not from the index.
  extraWords: computed(() => ({
    'ai-model-list': names(nonSemanticModels.value),
    'qwen-model': names(semanticModels.value),
  })),
})
provide(settingsSearchKey, search)
const { query, searching, list, results, counts } = search

const searchSummary = computed(() => {
  if (!searching.value) return ''
  const total = results.value.shown.size
  return total === 1 ? '1 setting matches' : `${total || 'No'} settings match`
})

function openGroup(id) {
  query.value = ''
  selectGroup(id)
}

async function openSetting({ id, section }) {
  showSection(section.id)
  await nextTick()
  // A setting may be left out while there is nothing to set.
  const row = content.value.querySelector(`[data-setting="${id}"]`) || content.value.querySelector(`#section-${section.id}`)
  if (!row) return
  row.scrollIntoView({ block: 'center' })
  row.tabIndex = -1
  row.focus({ preventScroll: true })
}

// Signing out, or a sign-in that ended, is not held up: nothing could be saved any more.
useLeaveGuard(() => (authStore.isAuthenticated && anythingUnsaved()
  ? 'Some settings are not saved yet. Leave and lose the changes?'
  : ''))

const content = ref(null)
useSectionLink({ showSection, found: () => { query.value = '' }, content, later: booruListInUse })

onMounted(async () => {
  loadSearchPredictionSetting()
  const serverSettings = isAdmin.value ? [loadSettings(), loadExtensionSettings()] : []
  // Not there on a server that is updated from outside.
  const updates = managed.value ? [] : [loadUpdateStatus(true), ...(isAdmin.value ? [refreshYtdlpStatus()] : [])]
  await Promise.all([...serverSettings, ...updates, loadAutoTags(), loadRuntimeStatus()])
  if (isAdmin.value) await loadAiModelDefaults()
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

<style src="./parts/settingsForms.css"></style>

<style scoped>
.settings-view {
  display: grid;
  grid-template-columns: 13rem minmax(0, 46rem);
  gap: 1.25rem 2.5rem;
  justify-content: center;
  align-items: start;
}

.search-empty {
  display: grid;
  gap: 0.75rem;
  justify-items: start;
  padding: 1.5rem;
  background: var(--bg-card);
  border: 1px solid var(--border);
  border-radius: 0.75rem;
}

/* A gap, not margins: hidden groups then leave no space behind. */
.settings-content {
  display: grid;
  grid-template-columns: minmax(0, 1fr);
  gap: 1.5rem;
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
