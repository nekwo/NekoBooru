import { ref, computed } from 'vue'
import { api } from '../../api'
import {
  loadAiModelRegistry,
  modelFlags,
  normalizeAiModelDefaults,
  normalizeAiProfileDefaults,
  profileRunSettings,
} from '../../ai'

// "AI Tag Selected": which model profile/stack to run on the selection and
// the settings sent with the backend auto-tag job.

// The batch panel's model checkboxes: every registry model flag (booru lookup
// is a setting, not a model, and stays out).
function batchModelOptions() {
  return modelFlags({ models: true }).map((flag) => ({
    key: flag.key,
    label: flag.key === 'qwenEnabled' ? 'Qwen Semantic' : flag.name,
    help: flag.description,
  }))
}

function defaultBatchAiSettings() {
  return {
    enabled: true,
    wdEnabled: true,
    characterModelEnabled: false,
    clEnabled: false,
    harukaEnabled: false,
    harukaLiteEnabled: false,
    ocrEnabled: false,
    whisperEnabled: false,
    qwenEnabled: false,
    semanticPoliticalEnabled: false,
    semanticModelId: 'qwen',
    generalThreshold: 0.35,
    characterThreshold: 0.45,
    unsafeThreshold: 0.7,
    sketchyThreshold: 0.65,
    maxTags: 40,
    videoMaxFrames: 4,
    applySafety: true,
    // Blank means the server's built-in prompt; its settings send the text in use.
    semanticPrompt: '',
    semanticPromptEnabled: true,
    semanticSearchEnabled: false,
  }
}

function selectedMediaSummary(posts) {
  return posts.reduce((acc, post) => {
    if (['.mp4', '.webm'].includes(post.extension)) acc.videos += 1
    else if (post.extension === '.gif') acc.gifs += 1
    else acc.images += 1
    return acc
  }, { images: 0, videos: 0, gifs: 0 })
}

export function useBatchAiTagging({ selection, operations }) {
  const { selectedIds, selectedItems } = selection
  const { busy, showMessage, beginBatchOperation, failBatchOperation, trackAutoJob } = operations

  const savedAutoTagSettings = ref({})
  const savedAutoTagProfileDefaults = ref({ custom: {}, anime: {}, realistic: {} })
  const batchAiProfile = ref('default')
  const batchAiSettings = ref(defaultBatchAiSettings())

  const batchAiProfiles = computed(() => [
    {
      id: 'default',
      label: 'Default',
      short: 'Saved settings',
      help: 'Uses the model checkboxes, thresholds, safety behavior, and prompt saved in Settings.',
    },
    {
      id: 'anime',
      label: 'Anime',
      short: profileStackSummary('anime'),
      help: 'Uses the Anime / Booru model stack saved in Settings.',
    },
    {
      id: 'realistic',
      label: 'Realistic',
      short: profileStackSummary('realistic'),
      help: 'Uses the Realistic model stack saved in Settings.',
    },
    {
      id: 'custom',
      label: 'Custom',
      short: profileStackSummary('custom'),
      help: 'Starts from the Custom model stack saved in Settings, then uses any edits shown in this batch panel.',
    },
  ])

  function profileStack(profileId) {
    if (profileId === 'custom') return normalizeAiModelDefaults(batchAiSettings.value)
    return normalizeAiModelDefaults(savedAutoTagProfileDefaults.value?.[profileId] || {})
  }

  function profileStackSummary(profileId) {
    const stack = profileStack(profileId)
    const names = modelFlags({ models: true }).filter((flag) => stack[flag.key]).map((flag) => flag.label)
    return names.length ? names.join(' + ') : 'No models enabled'
  }

  function batchAiRunSettings() {
    const base = {
      ...(savedAutoTagSettings.value || {}),
      enabled: true,
    }
    if (batchAiProfile.value === 'default') return base
    const counts = selectedMediaSummary(selectedItems.value)
    const hasVideo = counts.videos > 0
    if (batchAiProfile.value === 'custom') {
      const stack = normalizeAiModelDefaults(batchAiSettings.value)
      return {
        ...base,
        ...batchAiSettings.value,
        ...stack,
        semanticPoliticalEnabled: stack.qwenEnabled === true,
        whisperEnabled: hasVideo && stack.whisperEnabled === true,
        enabled: true,
      }
    }

    const profileSettings = profileRunSettings(batchAiProfile.value, {
      isVideo: hasVideo,
      profileStack: savedAutoTagProfileDefaults.value?.[batchAiProfile.value] || {},
      savedSettings: base,
    })
    return profileSettings ? { ...base, ...profileSettings, enabled: true } : base
  }

  async function loadBatchAiSettings() {
    try {
      const [settings, defaultsResult] = await Promise.all([
        api.getAutoTagSettings(),
        api.getAiModelDefaults(),
        loadAiModelRegistry(),
      ])
      const modelDefaults = normalizeAiModelDefaults(defaultsResult?.modelDefaults)
      savedAutoTagProfileDefaults.value = normalizeAiProfileDefaults(defaultsResult?.modelDefaults?.profileDefaults, modelDefaults)
      const customDefaults = savedAutoTagProfileDefaults.value.custom || modelDefaults
      savedAutoTagSettings.value = { ...settings }
      batchAiSettings.value = {
        ...defaultBatchAiSettings(),
        ...settings,
        ...customDefaults,
        enabled: true,
        semanticPoliticalEnabled: customDefaults.qwenEnabled === true,
        semanticModelId: settings.semanticModelId || 'qwen',
      }
    } catch (e) {
      console.error('Failed to load batch AI settings:', e)
    }
  }

  async function runBatchAutoTag(dryRun) {
    if (!selectedIds.value.length || busy.value) return
    busy.value = true
    try {
      beginBatchOperation(
        dryRun ? 'Starting AI preview job' : 'Starting AI run & apply job',
        'Sending selected post IDs and model settings to the backend.',
        selectedIds.value.length,
      )
      const job = await api.createAutoTagJob({
        mode: 'selected',
        dryRun,
        postIds: [...selectedIds.value],
        settings: batchAiRunSettings(),
      })
      trackAutoJob(job)
      showMessage(
        dryRun
          ? `AI preview job started for ${job.total ?? selectedIds.value.length} selected post(s). Review it in Settings.`
          : `AI run & apply job started for ${job.total ?? selectedIds.value.length} selected post(s).`,
      )
    } catch (e) {
      failBatchOperation(e.message)
      showMessage(`AI batch job failed: ${e.message}`, 'error')
    } finally {
      busy.value = false
    }
  }

  return {
    batchAiProfile,
    batchAiProfiles,
    batchAiSettings,
    batchModelOptions: computed(batchModelOptions),
    loadBatchAiSettings,
    runBatchAutoTag,
  }
}
