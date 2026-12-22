<template>
  <SettingsSection id="storage">
    <SettingItem id="data-folder" kind="group" :status="migrationPrompt.show ? null : migrationStatus" v-slot="{ control }">
      <p class="settings-note">In use now: <code>{{ currentSettings.data_dir || 'Loading...' }}</code></p>
      <input v-bind="control" v-model="dataDir" type="text" placeholder="Full path of the folder" aria-label="Data folder" spellcheck="false" />

      <div v-if="migrationPrompt.show" class="settings-callout" role="alert">
        <p><strong>Copy your data to the new folder?</strong></p>
        <dl class="settings-facts">
          <div><dt>From</dt><dd><code>{{ migrationPrompt.old_path }}</code></dd></div>
          <div><dt>To</dt><dd><code>{{ migrationPrompt.new_path }}</code></dd></div>
        </dl>
        <p>A large library can take a long time. Keep NekoBooru running until it is done. It restarts by itself at the end.</p>
        <div class="settings-inline">
          <button type="button" class="btn" @click="performMigration">Copy and switch</button>
          <button type="button" class="btn btn-secondary" @click="cancelMigration">Cancel</button>
        </div>
      </div>
      <p v-if="migrationStatus.show && migrationStatus.files_copied !== undefined" class="settings-note">
        Copied {{ migrationStatus.directories_copied }} folders and {{ migrationStatus.files_copied }} single files.
      </p>

      <SettingsSaveRow
        v-if="!migrationPrompt.show"
        label="Change folder"
        :busy="saving"
        :dirty="dataDirDirty"
        :disabled="!dataDir.trim() || !dataDirDirty"
        @save="saveSettings"
      >
        <button v-if="dataDirDirty" type="button" class="btn btn-secondary" @click="resetForm">Undo</button>
      </SettingsSaveRow>
    </SettingItem>
  </SettingsSection>

  <SettingsSection id="network">
    <SettingItem id="host" kind="field">
      <template #default="{ control }">
        <input v-bind="control" v-model="serverSettings.host" type="text" placeholder="127.0.0.1" spellcheck="false" />
      </template>
      <template v-if="openToNetwork" #after>
        <p class="settings-warning">
          Other devices on your network can open the login page with this value. Use it only on a network you trust.
        </p>
      </template>
    </SettingItem>
    <SettingItem id="port" kind="field" v-slot="{ control }">
      <input v-bind="control" v-model.number="serverSettings.port" type="number" min="1" max="65535" />
    </SettingItem>
    <SettingItem id="cors" kind="group" v-slot="{ control }">
      <textarea v-bind="control" v-model="serverSettings.cors_origins" aria-label="Other websites allowed to connect" rows="3" spellcheck="false"></textarea>
    </SettingItem>
    <SettingItem id="dev-port" kind="field" v-slot="{ control }">
      <input v-bind="control" v-model.number="serverSettings.frontend_port" type="number" min="1" max="65535" />
    </SettingItem>
    <SettingsSaveRow
      label="Save network address"
      :busy="savingServer"
      :dirty="serverDirty"
      :status="serverStatus"
      @save="saveServerSettings"
    />
    <p class="settings-note network-now">Address in use now: http://{{ currentSettings.host || '127.0.0.1' }}:{{ currentSettings.port || 8772 }}</p>
  </SettingsSection>
</template>

<script setup>
import SettingItem from './SettingItem.vue'
import SettingsSaveRow from './SettingsSaveRow.vue'
import SettingsSection from './SettingsSection.vue'

const props = defineProps({
  // The object returned by useSettingsServer().
  server: {
    type: Object,
    required: true,
  },
})

const {
  currentSettings,
  dataDir,
  dataDirDirty,
  saving,
  migrationPrompt,
  migrationStatus,
  saveSettings,
  performMigration,
  cancelMigration,
  resetForm,
  serverSettings,
  serverDirty,
  openToNetwork,
  savingServer,
  serverStatus,
  saveServerSettings,
} = props.server
</script>

<style scoped>
.network-now {
  margin-top: 0.75rem;
}
</style>
