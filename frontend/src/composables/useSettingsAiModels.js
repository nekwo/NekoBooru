// The Settings page's AI model defaults: the default-model cards per profile,
// saving them, and the Settings-only wording around the model registry. The
// model list, flag keys, per-model labels and the Anime / Realistic stacks come
// from the shared registry (useAiModelRegistry.js).
import { computed, ref } from 'vue'
import api from '../api/client'
import { useSavedCopy } from './useSavedCopy'
import {
  aiModelRegistry,
  aiProfileIds,
  builtInProfileStack,
  completeModelStack,
  isSemanticModel,
  loadAiModelRegistry,
  modelFlags,
  modelPipelineDescription,
  modelSettingKey,
  normalizeAiModelDefaults,
} from './useAiModelRegistry'

export { isSemanticModel, modelPipelineDescription, modelSettingKey }

// Saved stacks as stored: Custom falls back to `fallback`, the others to nothing.
function savedProfileStacks(raw = {}, fallback = {}) {
  const defaults = raw && typeof raw === 'object' ? raw : {}
  return aiProfileIds.reduce((memo, profileId) => {
    memo[profileId] = normalizeAiModelDefaults(defaults[profileId] || (profileId === 'custom' ? fallback : {}))
    return memo
  }, {})
}

export function profileModelDescription(profileId, model) {
  if (profileId === 'anime' && model.key === 'wdEnabled') return 'Usually off for anime; enable only if you want WD broad booru backup tags.'
  if (profileId === 'anime' && model.key === 'pixaiEnabled') return 'Recommended fast anime/Danbooru tagger for illustration-heavy posts.'
  if (profileId === 'realistic' && model.key === 'qwenEnabled') return 'When enabled, Qwen replaces WD for Realistic semantic runs.'
  if (profileId === 'realistic' && model.key === 'pixaiEnabled') return 'Optional; useful for stylized/anime-like realistic edits, otherwise keep off.'
  return model.description
}

export function semanticBackendDescription(model) {
  if (model.id === 'qwen') {
    return 'The most dependable version, but the largest download and the most graphics memory.'
  }
  if (model.id === 'qwen_gguf_q4') {
    return 'The fastest version, and the lightest on graphics memory.'
  }
  if (model.id === 'qwen_gguf_q8') {
    return 'More accurate than Q4, with a larger download and more graphics memory.'
  }
  return ''
}

export function useSettingsAiModels({ autoTag, models }) {
  const { autoTagSettings } = autoTag
  const { selectedSemanticModel } = models

  const aiModelDefaults = ref({})
  const aiModelProfileDefaults = ref({
    custom: {},
    anime: {},
    realistic: {},
  })
  const aiModelDefaultsPersisted = ref(false)
  const { dirty: aiModelDefaultsDirty, markSaved: markAiModelDefaultsSaved } = useSavedCopy(() => aiModelProfileDefaults.value)
  const savingAiModelDefaults = ref(false)
  const aiModelDefaultsStatus = ref({
    show: false,
    success: true,
    message: '',
  })

  async function loadAiModelDefaults() {
    try {
      const [result] = await Promise.all([api.getAiModelDefaults(), loadAiModelRegistry()])
      const modelDefaults = normalizeAiModelDefaults(result.modelDefaults)
      const profileDefaults = savedProfileStacks(result.modelDefaults?.profileDefaults, modelDefaults)
      aiModelDefaultsPersisted.value = Object.keys(modelDefaults).length > 0
      aiModelDefaults.value = modelDefaults
      aiModelProfileDefaults.value = profileDefaults
      hydrateAiModelDefaults()
    } catch (e) {
      console.error('Failed to load AI model defaults:', e)
      hydrateAiModelDefaults()
    }
    markAiModelDefaultsSaved()
  }

  async function saveAiModelDefaults() {
    savingAiModelDefaults.value = true
    aiModelDefaultsStatus.value.show = false
    try {
      hydrateAiModelDefaults()
      const result = await api.updateAiModelDefaults(aiModelDefaultsPayload())
      aiModelDefaults.value = normalizeAiModelDefaults(result.modelDefaults)
      aiModelProfileDefaults.value = savedProfileStacks(result.modelDefaults?.profileDefaults, aiModelDefaults.value)
      aiModelDefaultsPersisted.value = true
      hydrateAiModelDefaults()
      markAiModelDefaultsSaved()
      aiModelDefaultsStatus.value = {
        show: true,
        success: true,
        message: 'Tagging styles saved.',
      }
    } catch (e) {
      aiModelDefaultsStatus.value = {
        show: true,
        success: false,
        message: 'Could not save the tagging styles: ' + e.message,
      }
    } finally {
      savingAiModelDefaults.value = false
    }
  }

  // The live auto-tag settings as a stack: a flag never saved takes its
  // AutoTagOptions default, and a mirrored flag (semanticPoliticalEnabled)
  // also turns its source on.
  function autoTagDefaultsForAiModels() {
    const current = autoTagSettings.value || {}
    const mirrors = Object.entries(aiModelRegistry.value.mirroredFlags)
    return modelFlags().reduce((memo, flag) => {
      const value = current[flag.key]
      memo[flag.key] = value === undefined ? flag.defaultEnabled === true : value === true
      for (const [mirror, source] of mirrors) {
        if (source === flag.key && current[mirror] === true) memo[flag.key] = true
      }
      return memo
    }, {})
  }

  function hydrateAiModelDefaults() {
    const fallback = autoTagDefaultsForAiModels()
    const current = normalizeAiModelDefaults(aiModelDefaults.value)
    const customDefaults = modelFlags().reduce((memo, flag) => {
      memo[flag.key] = aiModelDefaultsPersisted.value && Object.prototype.hasOwnProperty.call(current, flag.key)
        ? current[flag.key]
        : fallback[flag.key]
      return memo
    }, {})
    aiModelDefaults.value = customDefaults
    const currentProfiles = savedProfileStacks(aiModelProfileDefaults.value, customDefaults)
    aiModelProfileDefaults.value = {
      custom: customDefaults,
      anime: hydrateProfileDefaults('anime', currentProfiles.anime),
      realistic: hydrateProfileDefaults('realistic', currentProfiles.realistic),
    }
  }

  function hydrateProfileDefaults(profileId, current) {
    if (aiModelDefaultsPersisted.value && Object.keys(current || {}).length) {
      return completeModelStack(current)
    }
    return completeModelStack(builtInProfileStack(profileId))
  }

  function aiModelDefaultsPayload() {
    const profiles = savedProfileStacks(aiModelProfileDefaults.value, normalizeAiModelDefaults(aiModelDefaults.value))
    return {
      ...completeModelStack(profiles.custom),
      profileDefaults: aiProfileIds.reduce((memo, profileId) => {
        memo[profileId] = completeModelStack(profiles[profileId])
        return memo
      }, {}),
    }
  }

  const aiDefaultModels = computed(() => modelFlags().map((flag) => ({
    key: flag.key,
    name: flag.key === 'qwenEnabled' ? (selectedSemanticModel.value?.name || flag.name) : flag.name,
    description: flag.description,
  })))

  const aiDefaultProfiles = computed(() => [
    {
      id: 'custom',
      name: 'Custom',
      description: 'Ticked when you choose Custom.',
    },
    {
      id: 'anime',
      name: 'Anime / Booru',
      description: 'For drawings and anime screenshots.',
    },
    {
      id: 'realistic',
      name: 'Realistic',
      description: 'For photos and realistic edits.',
    },
  ])

  function aiDefaultModelSummary(profileId = 'custom') {
    const defaults = aiModelProfileDefaults.value?.[profileId] || {}
    const count = modelFlags().filter((flag) => defaults[flag.key] === true).length
    return `${count} model${count === 1 ? '' : 's'} ticked`
  }
  return {
    aiModelDefaults,
    aiModelProfileDefaults,
    aiModelDefaultsPersisted,
    aiModelDefaultsDirty,
    savingAiModelDefaults,
    aiModelDefaultsStatus,
    loadAiModelDefaults,
    saveAiModelDefaults,
    hydrateAiModelDefaults,
    aiDefaultModels,
    aiDefaultProfiles,
    aiDefaultModelSummary,
  }
}
