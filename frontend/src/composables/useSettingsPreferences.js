// Search box options kept in this browser, and the browser extension's shared
// upload defaults.
import { ref } from 'vue'
import api from '../api/client'
import { useSavedCopy } from './useSavedCopy'

export function useSettingsPreferences() {
  const SEARCH_PREDICTION_KEY = 'nekobooru.searchPredictionEnabled'
  const NAME_PART_AUTOCOMPLETE_KEY = 'nekobooru.namePartAutocompleteEnabled'
  const searchPredictionEnabled = ref(false)
  const namePartAutocompleteEnabled = ref(false)
  const extensionSettings = ref({
    saveTweetTag: true,
    saveTweetUsername: false,
    saveSourcePageUrl: true,
    saveMediaUrl: false,
    saveSemanticAnalysis: false,
  })
  const savingExtension = ref(false)
  const extensionStatus = ref({
    show: false,
    success: true,
    message: '',
  })

  const { dirty: extensionDirty, markSaved: markExtensionSaved } = useSavedCopy(() => extensionSettings.value)
  const searchPredictionStatus = ref(null)
  const namePartStatus = ref(null)

  function loadSearchPredictionSetting() {
    searchPredictionEnabled.value = localStorage.getItem(SEARCH_PREDICTION_KEY) === 'true'
    namePartAutocompleteEnabled.value = localStorage.getItem(NAME_PART_AUTOCOMPLETE_KEY) === 'true'
  }

  function saveSearchPredictionSetting() {
    localStorage.setItem(SEARCH_PREDICTION_KEY, searchPredictionEnabled.value ? 'true' : 'false')
    searchPredictionStatus.value = { show: true, success: true, message: 'Saved in this browser.' }
  }

  function saveNamePartAutocompleteSetting() {
    localStorage.setItem(NAME_PART_AUTOCOMPLETE_KEY, namePartAutocompleteEnabled.value ? 'true' : 'false')
    namePartStatus.value = { show: true, success: true, message: 'Saved in this browser.' }
  }

  async function loadExtensionSettings() {
    try {
      const result = await api.getExtensionSettings()
      extensionSettings.value = {
        saveTweetTag: result.saveTweetTag !== false,
        saveTweetUsername: result.saveTweetUsername === true,
        saveSourcePageUrl: result.saveSourcePageUrl !== false,
        saveMediaUrl: result.saveMediaUrl === true,
        saveSemanticAnalysis: result.saveSemanticAnalysis === true,
      }
      markExtensionSaved()
    } catch (e) {
      console.error('Failed to load extension defaults:', e)
    }
  }

  async function saveExtensionSettings() {
    savingExtension.value = true
    extensionStatus.value.show = false
    try {
      extensionSettings.value = await api.updateExtensionSettings({
        saveTweetTag: extensionSettings.value.saveTweetTag !== false,
        saveTweetUsername: extensionSettings.value.saveTweetUsername === true,
        saveSourcePageUrl: extensionSettings.value.saveSourcePageUrl !== false,
        saveMediaUrl: extensionSettings.value.saveMediaUrl === true,
        saveSemanticAnalysis: extensionSettings.value.saveSemanticAnalysis === true,
      })
      markExtensionSaved()
      extensionStatus.value = {
        show: true,
        success: true,
        message: 'Extension defaults saved.',
      }
    } catch (e) {
      extensionStatus.value = {
        show: true,
        success: false,
        message: 'Failed to save extension defaults: ' + e.message,
      }
    } finally {
      savingExtension.value = false
    }
  }

  return {
    searchPredictionEnabled,
    namePartAutocompleteEnabled,
    searchPredictionStatus,
    namePartStatus,
    loadSearchPredictionSetting,
    saveSearchPredictionSetting,
    saveNamePartAutocompleteSetting,
    extensionSettings,
    extensionDirty,
    savingExtension,
    extensionStatus,
    loadExtensionSettings,
    saveExtensionSettings,
  }
}
