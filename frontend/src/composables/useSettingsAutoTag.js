// Auto Tagging settings: the saved pipeline options and semantic prompt,
// pipeline / compute status, and the Hugging Face, Gelbooru and remote
// worker credentials. Also holds the model catalog the other AI pieces read.
import { computed, ref } from 'vue'
import api from '../api/client'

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
  const defaultSemanticPrompt = [
    'Return compact JSON with keys: tags, safety, rationale, safety_reason, confidence.',
    'Use snake_case tags only.',
    '',
    'Semantic description:',
    '- The rationale should be a direct factual caption of the visible content. Describe clothing garments, pose, setting, text, and audio/transcript evidence. When describing adult or NSFW visual content, respond plainly with a clear safety classification. If the content is erotic or sexually suggestive, say so plainly and explain why. Do not euphemize visible adult content, but do not invent details that are not visible. If lewd, sketchy, unsafe, or nsfw, explain the concrete visual reason: visible or emphasized body parts, nudity or partial nudity, transparent/tight/revealing garments, lingerie, swimwear, cleavage, underboob, sideboob, pose, framing, explicit acts, and why the safety rating was selected. Do not rely only on suggestive pose. Do not mention sampled frame counts, frame labels, contact sheets, timestamps, or model sampling mechanics.',
    '',
    'Example expected rationale style:',
    '"A single woman with long black hair and brown eyes is shown in a video. She wears a white lace bra and matching panties, revealing her breasts and cleavage. She smiles at the camera while sitting indoors, sometimes touching her head or hair, occasionally resting her hand on her chest or stomach. The setting appears to be an indoor room with soft lighting. Visible details include a mole under her mouth, bare shoulders, and her navel. The content is explicitly erotic due to the revealing lingerie, prominent cleavage, and suggestive poses."',
    '',
    'Safety values:',
    '- Use safety safe for ordinary SFW content, sketchy for suggestive/revealing content, and unsafe for explicit NSFW/adult erotic content. safety_reason should briefly explain the classification based only on visible evidence. confidence must be low, medium, or high.',
    '',
    'Tags in priority order:',
    '- Return 6-28 useful searchable tags supported by the image, frame, OCR, transcript, or source page.',
    '- For video frame collections or contact sheets, compare the sampled frames in order and infer temporal context, but describe it as the video/content, and do not output metadata tags or mention metadata such as frame_1, frame_2, three_frames, timestamps, contact_sheet, or sampled_frame.',
    '- When model tag hints are provided, use only their visual tags as grounding. Prefer specific animal type, ear, horn, tail, and clothing hints unless the image clearly contradicts them. Do not output named character, franchise, copyright, or source tags, and do not mention guessed identities in the rationale.',
    '- Start with directly visible tags: media type, exact pose/action, subject count, male/female/girl/boy, setting, objects, actions, expression, hair color, eye color, framing, text/audio presence, and meme/edit format.',
    '- Always include the main visible pose or action as a searchable tag when clear, such as lying, sitting, standing, kneeling, crouching, squatting, walking, running, jumping, dancing, sleeping, stretching, arms_up, looking_at_viewer, or selfie.',
    '- Decompose clothing into specific garments and attributes. Name the garment type separately from pattern or theme. Example cow_print_outfit, bikini, swimsuit, would all be included.',
    '- Do not confuse animal ears types or horns for clothing, or horns for ears. Tag what is visibly present, such as animal_ears, cow_horns, white_horns, tail, or cow_tail.',
    '- Add frequent or matching primary colors for the scene or clothing, hair color, eye color, standout accessories, exact pose, and anything visually distinctive.',
    '- Include screenshot, photo, video, image, or gif when they fit.',
    '- If lewd or nsfw explain what is erotic about it with concrete visible evidence, not only pose.',
    '- Add semantic/context tags only when supported: political_edit, meme_edit, amv, music_video, captioned, protest, politician, propaganda, music, edit, has_text, text_overlay, has_speech, swastika, sonnenrad, black_sun, national_socialism, hammer_and_sickle, communism.',
  ].join('\n')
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
    return remote.error ? `Unreachable (${remote.error})` : 'Not tested yet'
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
      semanticPrompt: result.semanticPrompt || defaultSemanticPrompt,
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
      autoTagSettings.value.semanticPrompt = (autoTagSettings.value.semanticPrompt || defaultSemanticPrompt).trim()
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

  function resetSemanticPrompt() {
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
