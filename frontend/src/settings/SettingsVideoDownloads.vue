<template>
  <SettingsSection id="site-logins">
    <SettingItem id="cookies" kind="group" :status="cookiesStatus">
      <p class="settings-state" :class="currentSettings.ytdlp_cookies_configured ? 'is-ok' : 'is-missing'">
        {{ currentSettings.ytdlp_cookies_configured ? 'Cookies file uploaded' : 'No cookies file uploaded' }}
      </p>
      <input ref="cookiesFileInput" type="file" accept=".txt" hidden @change="handleCookiesFileSelect" />
      <div class="settings-inline">
        <button type="button" class="btn" :disabled="savingCookies" @click="triggerCookiesUpload">
          {{ savingCookies ? 'Working...' : currentSettings.ytdlp_cookies_configured ? 'Replace cookies file' : 'Upload cookies file' }}
        </button>
        <button
          v-if="currentSettings.ytdlp_cookies_configured"
          type="button"
          class="btn btn-danger"
          :disabled="savingCookies"
          @click="deleteCookiesFile"
        >Delete cookies file</button>
      </div>
    </SettingItem>
    <SettingItem id="cookies-for-everyone" :status="cookiesSharingStatus" v-slot="{ control }">
      <input
        v-bind="control"
        type="checkbox"
        :checked="currentSettings.ytdlp_cookies_for_everyone"
        :disabled="savingCookies"
        @change="setCookiesForEveryone"
      />
    </SettingItem>
  </SettingsSection>

  <SettingsSection id="video-downloader">
    <SettingItem id="ytdlp-status" kind="group">
      <p class="settings-state" :class="ytdlpStatus.installed ? 'is-ok' : 'is-missing'">
        {{ ytdlpStatus.installed ? `Ready, version ${ytdlpStatus.version || 'unknown'}` : 'Not installed' }}
      </p>
      <p v-if="youtubeState.text" class="settings-state" :class="youtubeState.ready ? 'is-ok' : 'is-missing'">{{ youtubeState.text }}</p>
      <p class="settings-note"><strong :class="ytdlpJobClass">{{ ytdlpJobLabel }}.</strong> {{ ytdlpJobDetail }}</p>
      <div class="settings-inline">
        <button type="button" class="btn btn-secondary" :disabled="ytdlpBusy" @click="startYtdlpUpdate('latest')">
          Install latest version
        </button>
        <button type="button" class="btn btn-secondary" :disabled="ytdlpBusy" @click="refreshYtdlpStatus">Check again</button>
      </div>
      <details class="settings-details">
        <summary>Technical details</summary>
        <dl class="settings-facts">
          <div><dt>Python</dt><dd><code :title="ytdlpStatus.python || ''">{{ ytdlpStatus.pythonDisplay || ytdlpStatus.python || 'unknown' }}</code></dd></div>
          <div><dt>Installed at</dt><dd><code :title="ytdlpStatus.path || ''">{{ ytdlpStatus.pathDisplay || ytdlpStatus.path || 'not found' }}</code></dd></div>
        </dl>
        <template v-if="ytdlpStatus.job?.output">
          <p class="settings-note">Output of the last update</p>
          <pre class="settings-output">{{ ytdlpStatus.job.output }}</pre>
        </template>
      </details>
    </SettingItem>

    <SettingItem id="ytdlp-policy" kind="field" v-slot="{ control }">
      <select v-bind="control" v-model="ytdlpSettings.updatePolicy">
        <option value="manual">No, I update it myself</option>
        <option value="startup_latest">Install the latest version</option>
        <option value="startup_pinned">Install the fixed version</option>
      </select>
    </SettingItem>

    <SettingItem id="ytdlp-pinned" kind="field">
      <template #default="{ control }">
        <input v-bind="control" v-model="ytdlpSettings.pinnedVersion" type="text" placeholder="2026.03.17" />
      </template>
      <template #after>
        <div class="settings-inline">
          <button
            type="button"
            class="btn btn-secondary"
            :disabled="ytdlpBusy || !ytdlpSettings.pinnedVersion.trim()"
            @click="startYtdlpUpdate(ytdlpSettings.pinnedVersion)"
          >Install fixed version now</button>
          <a href="https://github.com/yt-dlp/yt-dlp/releases" target="_blank" rel="noreferrer">See all yt-dlp versions</a>
        </div>
      </template>
    </SettingItem>

    <SettingsSaveRow
      label="Save downloader settings"
      :disabled="ytdlpBusy"
      :dirty="ytdlpDirty"
      :status="ytdlpMessage"
      @save="saveYtdlpSettings"
    />
  </SettingsSection>
</template>

<script setup>
import { SettingItem, SettingsSaveRow, SettingsSection } from './parts'

const props = defineProps({
  // The object returned by useSettingsYtdlp().
  ytdlp: {
    type: Object,
    required: true,
  },
  // The object returned by useSettingsServer().
  server: {
    type: Object,
    required: true,
  },
})

const {
  cookiesFileInput,
  savingCookies,
  cookiesStatus,
  cookiesSharingStatus,
  ytdlpStatus,
  ytdlpSettings,
  ytdlpDirty,
  ytdlpBusy,
  ytdlpMessage,
  ytdlpJobLabel,
  ytdlpJobDetail,
  ytdlpJobClass,
  youtubeState,
  triggerCookiesUpload,
  handleCookiesFileSelect,
  setCookiesForEveryone,
  deleteCookiesFile,
  refreshYtdlpStatus,
  saveYtdlpSettings,
  startYtdlpUpdate,
} = props.ytdlp

const { currentSettings } = props.server
</script>
