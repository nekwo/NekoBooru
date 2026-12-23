// Data storage (data directory and migration) and the server bind settings.
import { computed, ref } from 'vue'
import api from '../api'
import { useSavedCopy } from '../ui'
import { waitForRestart } from './waitForRestart.js'

export function useSettingsServer() {
  const currentSettings = ref({})
  const loadStatus = ref(null)
  const dataDir = ref('')
  const saving = ref(false)
  const serverSettings = ref({
    host: '127.0.0.1',
    port: 8772,
    frontend_port: 5173,
    cors_origins: '',
  })
  const savingServer = ref(false)
  const serverStatus = ref({
    show: false,
    success: false,
    message: '',
  })
  const { dirty: serverDirty, markSaved: markServerSaved } = useSavedCopy(() => serverSettings.value)
  const dataDirDirty = computed(() => dataDir.value !== (currentSettings.value.data_dir || ''))
  const openToNetwork = computed(() => !['127.0.0.1', 'localhost', '::1', ''].includes(String(serverSettings.value.host || '').trim()))

  const migrationPrompt = ref({
    show: false,
    old_path: '',
    new_path: '',
  })

  const migrationStatus = ref({
    show: false,
    success: false,
    message: '',
    details: null,
  })

  async function loadSettings() {
    try {
      currentSettings.value = await api.getSettings()
      dataDir.value = currentSettings.value.data_dir || ''
      serverSettings.value = {
        host: currentSettings.value.host || '127.0.0.1',
        port: currentSettings.value.port || 8772,
        frontend_port: currentSettings.value.frontend_port || 5173,
        cors_origins: currentSettings.value.cors_origins || '',
      }
      markServerSaved()
    } catch (e) {
      loadStatus.value = { show: true, success: false, message: 'Could not load the settings: ' + e.message + '. Reload the page to try again.' }
    }
  }

  async function saveServerSettings() {
    savingServer.value = true
    serverStatus.value.show = false
    try {
      const result = await api.updateServerSettings({
        host: serverSettings.value.host,
        port: Number(serverSettings.value.port || 8772),
        frontend_port: Number(serverSettings.value.frontend_port || 5173),
        cors_origins: serverSettings.value.cors_origins,
      })
      serverStatus.value = {
        show: true,
        success: true,
        message: result.restartRequired
          ? 'Network address saved. Restart NekoBooru to use it.'
          : 'Network address saved.',
      }
      await loadSettings()
    } catch (e) {
      serverStatus.value = {
        show: true,
        success: false,
        message: 'Could not save the network address: ' + e.message,
      }
    } finally {
      savingServer.value = false
    }
  }

  async function saveSettings() {
    if (!dataDir.value.trim()) {
      return
    }

    saving.value = true
    migrationPrompt.value.show = false
    migrationStatus.value.show = false

    try {
      const result = await api.updateDataDir(dataDir.value.trim(), false)
    
      if (result.needs_migration) {
        // Show migration prompt
        migrationPrompt.value = {
          show: true,
          old_path: result.old_path,
          new_path: result.new_path,
        }
      } else {
        // Successfully updated
        migrationStatus.value = { show: true, success: true, message: result.message }
        await afterFolderChange(result)
      }
    } catch (e) {
      migrationStatus.value = { show: true, success: false, message: 'Could not change the data folder: ' + e.message }
    } finally {
      saving.value = false
    }
  }

  async function afterFolderChange({ restarting, instance }) {
    if (restarting) {
      const say = (text) => {
        migrationStatus.value = { ...migrationStatus.value, waiting: true, message: `The new folder is saved. ${text}` }
      }
      try {
        await waitForRestart(instance, say)
      } catch (e) {
        migrationStatus.value = { ...migrationStatus.value, waiting: false, success: false, message: 'The new folder is saved, but the restart failed: ' + e.message }
        return
      }
      window.location.reload()
    } else {
      await loadSettings()
    }
  }

  async function performMigration() {
    saving.value = true
    migrationPrompt.value.show = false

    try {
      const result = await api.updateDataDir(dataDir.value.trim(), true)
    
      migrationStatus.value = {
        show: true,
        success: result.success || false,
        message: result.message || (result.success ? 'Migration completed successfully' : 'Migration failed'),
        details: result.migration || null,
        files_copied: result.migration?.files_copied,
        directories_copied: result.migration?.directories_copied,
      }

      if (result.success) await afterFolderChange(result)
    } catch (e) {
      migrationStatus.value = {
        show: true,
        success: false,
        message: 'Migration failed: ' + e.message,
        details: null,
      }
    } finally {
      saving.value = false
    }
  }

  function cancelMigration() {
    migrationPrompt.value.show = false
    dataDir.value = currentSettings.value.data_dir || ''
  }

  function resetForm() {
    dataDir.value = currentSettings.value.data_dir || ''
    migrationPrompt.value.show = false
    migrationStatus.value.show = false
  }

  return {
    currentSettings,
    loadStatus,
    dataDir,
    dataDirDirty,
    saving,
    serverSettings,
    savingServer,
    serverStatus,
    serverDirty,
    openToNetwork,
    migrationPrompt,
    migrationStatus,
    loadSettings,
    saveServerSettings,
    saveSettings,
    performMigration,
    cancelMigration,
    resetForm,
  }
}
