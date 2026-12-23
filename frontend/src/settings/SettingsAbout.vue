<template>
  <SettingsSection id="about">
    <SettingItem id="managed-server" kind="group" />

    <SettingItem id="about-status" kind="group">
      <dl class="settings-facts">
        <div>
          <dt>NekoBooru</dt>
          <dd>{{ runtimeStatus.app?.version || 'unknown version' }}, {{ runtimeStatus.app?.packaged ? 'installed app' : 'run from source code' }}</dd>
        </div>
        <div>
          <dt>Video tools</dt>
          <dd>{{ runtimeToolSummary }} (ffmpeg, ffprobe, yt-dlp)</dd>
        </div>
        <div>
          <dt>AI software</dt>
          <dd>
            <span class="settings-state" :class="runtimeStatus.ai?.runtimeInstalled ? 'is-ok' : 'is-missing'">
              {{ runtimeStatus.ai?.runtimeInstalled ? 'Installed' : 'Not installed by NekoBooru' }}
            </span>
            {{ runtimeAiSummary }}
          </dd>
        </div>
        <div>
          <dt>Extension helper</dt>
          <dd>
            <span class="settings-state" :class="runtimeStatus.nativeHost?.installed ? 'is-ok' : 'is-missing'">
              {{ runtimeStatus.nativeHost?.installed ? 'Set up' : 'Not set up' }}
            </span>
            Lets the extension in Chrome or Brave start NekoBooru
          </dd>
        </div>
      </dl>
      <button type="button" class="btn btn-secondary btn-sm" @click="loadRuntimeStatus">Check again</button>
    </SettingItem>

    <SettingItem id="terms-read" kind="group">
      <p v-if="authStore.hasTerms === false" class="settings-note">This server has none.</p>
      <router-link v-else to="/terms">Read the terms of use</router-link>
    </SettingItem>

    <!-- An older server does not say these two. -->
    <SettingItem v-if="runtimeStatus.disk" id="disk-room" kind="group">
      <p class="settings-note">
        {{ diskRoomText(runtimeStatus.disk) }}
        New uploads and downloads are refused below {{ formatBytes(runtimeStatus.disk.minFreeBytes) }}.
      </p>
      <p v-if="runtimeStatus.disk.warning" class="settings-warning"><strong>{{ runtimeStatus.disk.warning }}</strong> {{ HOW_TO_MAKE_ROOM }}</p>
    </SettingItem>

    <SettingItem v-if="runtimeStatus.backgroundFailures" id="background-failures" kind="group">
      <p v-if="!runtimeStatus.backgroundFailures.length" class="settings-state is-ok">Nothing failed</p>
      <dl v-else class="settings-facts">
        <div v-for="failure in runtimeStatus.backgroundFailures" :key="failure.what">
          <dt>{{ failure.what }}</dt>
          <dd>
            {{ failure.message }}
            <small v-if="failure.at">Last on {{ localTime(failure.at) }}</small>
          </dd>
        </div>
      </dl>
    </SettingItem>

    <SettingItem id="about-folders" kind="group">
      <dl class="settings-facts">
        <div v-for="[name, path] in folders" :key="name">
          <dt>{{ name }}</dt>
          <dd v-if="path === ''">In object storage</dd>
          <dd v-else><code>{{ path || 'unknown' }}</code></dd>
        </div>
      </dl>
      <p v-if="folders.some(([, path]) => path === '')" class="settings-note">Object storage is experimental: not tried with a real provider yet.</p>
    </SettingItem>
  </SettingsSection>
</template>

<script setup>
import { computed } from 'vue'
import { formatBytes, serverTime } from '../ui'
import { SettingItem, SettingsSection } from './parts'
import { HOW_TO_MAKE_ROOM, diskRoomText, useAuthStore } from '../account'

const props = defineProps({
  // The object returned by useSettingsRuntime().
  runtime: {
    type: Object,
    required: true,
  },
  // The object returned by useSettingsServer().
  server: {
    type: Object,
    required: true,
  },
})

const { runtimeStatus, runtimeAiSummary, runtimeToolSummary, loadRuntimeStatus } = props.runtime
const { currentSettings } = props.server
const authStore = useAuthStore()

const localTime = (at) => serverTime(at).toLocaleString()

// Pictures in object storage have no folder: those two are empty then.
const folders = computed(() => {
  const paths = runtimeStatus.value.paths || {}
  return [
    ['Data', paths.dataDir],
    ['Database', currentSettings.value.database_path],
    ['Posts', currentSettings.value.posts_dir],
    ['Thumbnails', currentSettings.value.thumbs_dir],
    ['Uploads', currentSettings.value.uploads_dir],
    ['Settings', paths.configDir],
    ['AI models', paths.modelsDir],
    ['AI software', paths.aiVenv],
    ['Logs', paths.logsDir],
    ['Program', runtimeStatus.value.app?.appDir],
  ]
})
</script>
