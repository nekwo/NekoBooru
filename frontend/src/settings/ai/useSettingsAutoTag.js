// Auto Tagging settings: the saved pipeline options and semantic prompt,
// pipeline / compute status, and the Hugging Face, Gelbooru and remote
// worker credentials. Also holds the model catalog the other AI pieces read.
import { computed, ref } from 'vue'
import api from '../../api'
import { loadAiModelRegistry } from '../../ai'

// A worker that answers but does not do the job needs something else from the
// person than one that does not answer at all.
const WORKER_PROBLEMS = {
  worker_starting: 'The AI worker is still starting. Check again in a moment.',
  worker_error_401: 'The other computer answered but refused the worker token. Enter the same token here and there.',
  worker_error_403: 'The other computer answered but has no worker token yet. Save the same token here and there.',
  worker_error_404: 'The other computer answered but its NekoBooru is too old. Update NekoBooru there, or check the address.',
}

export function useSettingsAutoTag() {
  const autoTagSettings = ref({})
  const autoTagStatus = ref({})
  const savingAutoTags = ref(false)
  // What the server holds. The page edits autoTagSettings; the two differ until
  // a save. Empty until the first load, and then nothing may be saved: the
  // server fills missing options with defaults and would lose the real ones.
  const savedAutoTagSettings = ref({})
  const autoTagDirty = computed(() =>
    JSON.stringify(autoTagSettings.value) !== JSON.stringify(savedAutoTagSettings.value)
  )
  const autoTagSaveStatus = ref(null)
  // Feedback for the switches that save at once, by setting key.
  const switchStatus = ref({})
  const workerStatus = ref(null)
  const promptStatus = ref(null)
  const huggingFaceToken = ref('')
  const savingToken = ref(false)
  const gelbooruUserId = ref('')
  const gelbooruApiKey = ref('')
  const savingGelbooruCredentials = ref(false)
  const gelbooruCredentialsMessage = ref({ show: false, success: false, message: '' })
  const modelCatalog = ref([])
  const modelDownloadJob = ref(null)
  const workerToken = ref('')
  const savingWorkerToken = ref(false)
  const testingWorker = ref(false)
  const modelStatusMessage = ref({
    show: false,
    success: false,
    message: '',
  })
  const aiRuntimeMissing = computed(() => {
    // When offloading to a remote worker, the runtime lives on the worker, not here.
    if (autoTagSettings.value.remoteEnabled) return false
    const deps = autoTagStatus.value.dependencies || {}
    // Nothing can run without at least an inference runtime. ONNX powers the
    // baseline WD/Camie taggers; torch powers OCR/Whisper/Qwen.
    return !deps.onnxruntime && !deps.torch
  })

  const remoteWorkerSummary = computed(() => {
    const remote = autoTagStatus.value.remote || {}
    if (!autoTagSettings.value.remoteEnabled) return 'Runs on this server'
    if (!remote.url) return 'No address saved yet'
    if (remote.reachable) {
      const torch = remote.worker?.torch || {}
      const where = torch.cudaAvailable
        ? `GPU: ${torch.devices?.[0]?.name || 'CUDA'}`
        : (torch.available ? 'worker on CPU' : 'worker has no torch')
      return `Connected (${where})`
    }
    if (!remote.error) return 'Not tested yet'
    return WORKER_PROBLEMS[remote.error] || `Unreachable (${remote.error})`
  })

  const effectiveTorch = computed(() => {
    const remote = autoTagStatus.value.remote || {}
    if (autoTagSettings.value.remoteEnabled && remote.reachable && remote.worker?.torch) {
      return remote.worker.torch
    }
    return autoTagStatus.value.torch || {}
  })

  const effectiveOnnxReady = computed(() => {
    const remote = autoTagStatus.value.remote || {}
    if (autoTagSettings.value.remoteEnabled && remote.reachable && remote.worker?.onnx) {
      return !!remote.worker.onnx.availableProviders?.length || !!remote.worker.onnx.available
    }
    return !!autoTagStatus.value.dependencies?.onnxruntime
  })

  const torchSummary = computed(() => {
    const torch = effectiveTorch.value
    if (!torch.available) return 'Not available, torch is missing'
    if (!torch.cudaAvailable) return 'Processor (CPU)'
    const first = torch.devices?.[0]
    return first ? first.name : 'Graphics card (CUDA)'
  })

  const torchDeviceDetail = computed(() => {
    const torch = effectiveTorch.value
    const qwen = autoTagStatus.value.qwenDevice || {}
    if (!torch.available) return 'Install torch before using Qwen, OCR, or Whisper.'
    if (!torch.cudaAvailable) return 'The installed AI software cannot use a graphics card. Models run on the processor, which is slow for Qwen.'
    const devices = (torch.devices || [])
      .map((device) => `${device.name} with ${device.totalMemoryGb} GB of graphics memory`)
      .join(', ')
    const loaded = qwen.loaded ? `Qwen loaded via ${qwen.device || 'device map'}.` : 'Qwen is not loaded.'
    return `${devices || 'CUDA device detected'}. ${loaded}`
  })

  const settingsLoaded = () => Object.keys(savedAutoTagSettings.value).length > 0
  const NOT_LOADED = 'The AI settings have not loaded. Reload the page and try again.'

  // The settings as the server sent them, with the defaults the page relies on.
  function adoptAutoTagSettings(result) {
    const settings = {
      ...result,
      wdEnabled: result.wdEnabled !== false,
      torchDevice: result.torchDevice || 'auto',
      semanticPromptEnabled: result.semanticPromptEnabled !== false,
      semanticSearchEnabled: result.semanticSearchEnabled === true,
      saveSemanticAnalysis: result.saveSemanticAnalysis === true,
      semanticModelId: result.semanticModelId || 'qwen',
      qwenVideoUseFps: result.qwenVideoUseFps === true,
      qwenVideoMaxFrames: Number(result.qwenVideoMaxFrames || 20),
    }
    autoTagSettings.value = { ...settings }
    savedAutoTagSettings.value = settings
  }

  // Saves everything edited on the page. Returns whether it worked.
  async function saveAutoTagSettings() {
    if (!settingsLoaded()) {
      autoTagSaveStatus.value = { show: true, success: false, message: NOT_LOADED }
      return false
    }
    savingAutoTags.value = true
    autoTagSaveStatus.value = null
    try {
      adoptAutoTagSettings(await api.updateAutoTagSettings(autoTagSettings.value))
      promptStatus.value = null
      autoTagSaveStatus.value = { show: true, success: true, message: 'AI settings saved.' }
      autoTagStatus.value = await api.getAutoTagStatus()
      return true
    } catch (e) {
      autoTagSaveStatus.value = { show: true, success: false, message: 'Could not save the AI settings: ' + e.message }
      return false
    } finally {
      savingAutoTags.value = false
    }
  }

  function discardAutoTagChanges() {
    autoTagSettings.value = { ...savedAutoTagSettings.value }
    autoTagSaveStatus.value = null
    promptStatus.value = null
  }

  // Saves one switch at once and leaves other unsaved edits as they are.
  async function saveAutoTagSwitch(key) {
    const wanted = autoTagSettings.value[key] === true
    const report = (success, message) => {
      switchStatus.value = { ...switchStatus.value, [key]: { show: true, success, message } }
    }
    if (!settingsLoaded()) {
      autoTagSettings.value[key] = !wanted
      report(false, NOT_LOADED)
      return false
    }
    savingAutoTags.value = true
    try {
      const result = await api.updateAutoTagSettings({ ...savedAutoTagSettings.value, [key]: wanted })
      const value = result[key] === true
      savedAutoTagSettings.value = { ...savedAutoTagSettings.value, [key]: value }
      autoTagSettings.value = { ...autoTagSettings.value, [key]: value }
      report(true, value ? 'Saved. Now on.' : 'Saved. Now off.')
      autoTagStatus.value = await api.getAutoTagStatus()
      return true
    } catch (e) {
      autoTagSettings.value[key] = savedAutoTagSettings.value[key] === true
      report(false, 'Could not save: ' + e.message)
      return false
    } finally {
      savingAutoTags.value = false
    }
  }

  async function resetSemanticPrompt() {
    const { defaultSemanticPrompt } = await loadAiModelRegistry()
    if (!defaultSemanticPrompt) {
      promptStatus.value = { show: true, success: false, message: 'Could not load the built-in instructions. Try again.' }
      return
    }
    autoTagSettings.value.semanticPrompt = defaultSemanticPrompt
    promptStatus.value = { show: true, success: true, message: 'Built-in instructions restored. Save AI settings to keep them.' }
  }

  async function refreshAutoTagStatus() {
    try {
      const [statusResult, modelsResult] = await Promise.all([
        api.getAutoTagStatus(),
        api.getAutoTagModels(),
      ])
      autoTagStatus.value = statusResult
      modelCatalog.value = modelsResult.models || []
      modelDownloadJob.value = modelsResult.downloadJob
    } catch (e) {
      modelStatusMessage.value = { show: true, success: false, message: 'Could not refresh the AI status: ' + e.message }
    }
  }

  async function saveHuggingFaceToken() {
    if (!huggingFaceToken.value.trim()) return
    savingToken.value = true
    modelStatusMessage.value.show = false
    try {
      autoTagStatus.value = await api.saveHuggingFaceToken(huggingFaceToken.value.trim())
      huggingFaceToken.value = ''
      modelStatusMessage.value = {
        show: true,
        success: true,
        message: 'Hugging Face token saved.',
      }
    } catch (e) {
      modelStatusMessage.value = {
        show: true,
        success: false,
        message: 'Failed to save Hugging Face token: ' + e.message,
      }
    } finally {
      savingToken.value = false
    }
  }

  async function deleteHuggingFaceToken() {
    if (!window.confirm('Forget the Hugging Face token? Models with a licence cannot be downloaded without it.')) return
    savingToken.value = true
    modelStatusMessage.value.show = false
    try {
      autoTagStatus.value = await api.deleteHuggingFaceToken()
      modelStatusMessage.value = {
        show: true,
        success: true,
        message: 'Hugging Face token removed.',
      }
    } catch (e) {
      modelStatusMessage.value = {
        show: true,
        success: false,
        message: 'Failed to remove Hugging Face token: ' + e.message,
      }
    } finally {
      savingToken.value = false
    }
  }

  async function saveGelbooruCredentials() {
    const userId = gelbooruUserId.value.trim()
    const apiKey = gelbooruApiKey.value.trim()
    if (!userId || !apiKey) return
    savingGelbooruCredentials.value = true
    gelbooruCredentialsMessage.value.show = false
    try {
      autoTagStatus.value = await api.saveGelbooruCredentials(userId, apiKey)
      gelbooruUserId.value = ''
      gelbooruApiKey.value = ''
      gelbooruCredentialsMessage.value = {
        show: true,
        success: true,
        message: 'Gelbooru API credentials saved.',
      }
    } catch (e) {
      gelbooruCredentialsMessage.value = {
        show: true,
        success: false,
        message: 'Failed to save Gelbooru credentials: ' + e.message,
      }
    } finally {
      savingGelbooruCredentials.value = false
    }
  }

  async function deleteGelbooruCredentials() {
    if (!window.confirm('Forget the Gelbooru credentials? Gelbooru searches stop working until you enter them again.')) return
    savingGelbooruCredentials.value = true
    gelbooruCredentialsMessage.value.show = false
    try {
      autoTagStatus.value = await api.deleteGelbooruCredentials()
      gelbooruUserId.value = ''
      gelbooruApiKey.value = ''
      gelbooruCredentialsMessage.value = {
        show: true,
        success: true,
        message: 'Gelbooru API credentials removed.',
      }
    } catch (e) {
      gelbooruCredentialsMessage.value = {
        show: true,
        success: false,
        message: 'Failed to remove Gelbooru credentials: ' + e.message,
      }
    } finally {
      savingGelbooruCredentials.value = false
    }
  }

  async function saveWorkerToken() {
    if (!workerToken.value.trim()) return
    savingWorkerToken.value = true
    workerStatus.value = null
    try {
      autoTagStatus.value = await api.saveTaggerWorkerToken(workerToken.value.trim())
      workerToken.value = ''
      workerStatus.value = { show: true, success: true, message: 'Worker token saved.' }
    } catch (e) {
      workerStatus.value = { show: true, success: false, message: 'Could not save the worker token: ' + e.message }
    } finally {
      savingWorkerToken.value = false
    }
  }

  async function deleteWorkerToken() {
    if (!window.confirm('Forget the worker token? The other computer may refuse to tag until you enter it again.')) return
    savingWorkerToken.value = true
    try {
      autoTagStatus.value = await api.deleteTaggerWorkerToken()
      workerStatus.value = { show: true, success: true, message: 'Worker token removed.' }
    } catch (e) {
      workerStatus.value = { show: true, success: false, message: 'Could not remove the worker token: ' + e.message }
    } finally {
      savingWorkerToken.value = false
    }
  }

  async function testWorker() {
    testingWorker.value = true
    try {
      // Persist URL/enabled first so the backend probes the right worker.
      if (await saveAutoTagSettings()) await refreshAutoTagStatus()
    } finally {
      testingWorker.value = false
    }
  }

  return {
    autoTagSettings,
    autoTagStatus,
    savingAutoTags,
    autoTagDirty,
    autoTagSaveStatus,
    switchStatus,
    workerStatus,
    promptStatus,
    huggingFaceToken,
    savingToken,
    gelbooruUserId,
    gelbooruApiKey,
    savingGelbooruCredentials,
    gelbooruCredentialsMessage,
    modelCatalog,
    modelDownloadJob,
    workerToken,
    savingWorkerToken,
    testingWorker,
    modelStatusMessage,
    aiRuntimeMissing,
    remoteWorkerSummary,
    effectiveTorch,
    effectiveOnnxReady,
    torchSummary,
    torchDeviceDetail,
    adoptAutoTagSettings,
    saveAutoTagSettings,
    saveAutoTagSwitch,
    discardAutoTagChanges,
    resetSemanticPrompt,
    refreshAutoTagStatus,
    saveHuggingFaceToken,
    deleteHuggingFaceToken,
    saveGelbooruCredentials,
    deleteGelbooruCredentials,
    saveWorkerToken,
    deleteWorkerToken,
    testWorker,
  }
}
