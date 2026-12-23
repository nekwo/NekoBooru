// Runtime & packaging status, the optional AI runtime installer, app
// update checks, and restarting the packaged app.
import { computed, onUnmounted, ref } from 'vue'
import api from '../api'
import { useSavedCopy } from '../ui'
import { waitForRestart } from './waitForRestart.js'

export function useSettingsRuntime({ autoTag, isAdmin, managed }) {
  const { refreshAutoTagStatus } = autoTag

  const runtimeStatus = ref({})
  const updateStatus = ref({})
  const updateSettings = ref({
    owner: 'm0nnnna',
    repo: 'NekoBooru',
    channel: 'stable',
    autoCheck: true,
    autoDownload: false,
    includePrereleases: false,
  })
  const { dirty: updateDirty, markSaved: markUpdateSaved } = useSavedCopy(() => updateSettings.value)
  const updateBusy = ref(false)
  const updateMessage = ref({
    show: false,
    success: false,
    message: '',
  })
  const aiRuntimeProfiles = ref([])
  const aiRuntimeInstalled = ref({})
  const selectedAiRuntimeProfile = ref('auto')
  const aiRuntimeJob = ref(null)
  const aiRuntimeBusy = ref(false)
  const aiRuntimeMessage = ref({
    show: false,
    success: false,
    message: '',
  })
  const restartBusy = ref(false)
  const restartMessage = ref({
    show: false,
    success: true,
    message: '',
  })
  const recheckingRuntime = ref(false)
  let aiRuntimePollTimer = null

  const runtimeAiSummary = computed(() => {
    const ai = runtimeStatus.value.ai || {}
    if (ai.runtimeInstalled) return ai.profile || 'installed'
    const receiptError = ai.receipt?.error
    if (receiptError) return `receipt error: ${receiptError}`
    return managed.value ? '' : 'An admin can set it up under AI tagging.'
  })

  const runtimeToolSummary = computed(() => {
    const tools = runtimeStatus.value.tools || {}
    const ready = ['ffmpeg', 'ffprobe', 'ytdlp'].filter((key) => tools[key]?.available).length
    return `${ready}/3 ready`
  })

  const aiRuntimeProfileRows = computed(() => aiRuntimeProfiles.value.length
    ? aiRuntimeProfiles.value
    : [
        { id: 'auto', label: 'Auto-detect NVIDIA GPU', description: 'Pick GPU, legacy GPU, or CPU automatically.', downloadSize: '~3-8 GB', vram: 'Depends on models' },
        { id: 'cpu', label: 'Local CPU AI', description: 'No CUDA required. Slower, but simple.', downloadSize: '~3-5 GB', vram: '0 GB' },
        { id: 'gpu-cu128', label: 'Local NVIDIA AI', description: 'CUDA 12.8 for newer NVIDIA GPUs.', downloadSize: '~6-8 GB', vram: 'Model dependent' },
        { id: 'gpu-cu126-legacy', label: 'Local legacy NVIDIA AI', description: 'CUDA 12.6 for GTX 10-series/Pascal.', downloadSize: '~6-8 GB', vram: 'Model dependent' },
        { id: 'remote', label: 'Remote/server AI', description: 'Use another GPU machine instead of local CUDA wheels.', downloadSize: '0 GB on this client', vram: 'Remote worker' },
      ])

  const aiRuntimeInstallProgress = computed(() => {
    if (!aiRuntimeJob.value) return 0
    return Math.max(0, Math.min(100, Number(aiRuntimeJob.value.progress || 0)))
  })

  const aiSetupCommand = computed(() =>
    ({
      cpu: 'nekobooru --install-ai --profile cpu',
      'gpu-cu128': 'nekobooru --install-ai --profile gpu-cu128',
      'gpu-cu126-legacy': 'nekobooru --install-ai --profile gpu-cu126-legacy',
      remote: 'Nothing to install. Set the worker address under “Where AI runs”.',
      auto: 'nekobooru --install-ai --profile auto',
    }[selectedAiRuntimeProfile.value] || 'nekobooru --install-ai --profile auto')
  )

  async function loadRuntimeStatus() {
    try {
      const [status, profiles] = await Promise.all([
        api.getRuntimeStatus(),
        isAdmin.value && !managed.value ? api.getAiRuntimeProfiles() : {},
      ])
      runtimeStatus.value = status || {}
      aiRuntimeProfiles.value = profiles.profiles || []
      aiRuntimeInstalled.value = { profile: profiles.installed?.profile, outdated: profiles.outdated === true }
      aiRuntimeJob.value = profiles.installJob || aiRuntimeJob.value
      aiRuntimeBusy.value = ['queued', 'running', 'cancelling'].includes(aiRuntimeJob.value?.status)
      if (aiRuntimeBusy.value) startAiRuntimePolling()
    } catch (e) {
      aiRuntimeMessage.value = {
        show: true,
        success: false,
        message: 'Failed to load runtime status: ' + e.message,
      }
    }
  }

  async function restartNekoBooru() {
    if (restartBusy.value || !runtimeStatus.value.restart?.available) return
    if (!window.confirm('Restart NekoBooru now? Everyone is disconnected for a moment, and running jobs stop.')) return
    restartBusy.value = true
    const say = (message) => { restartMessage.value = { show: true, success: true, waiting: true, message } }
    say('Asking NekoBooru to restart...')
    try {
      const { instance } = await api.restartApp()
      await waitForRestart(instance, say)
      restartMessage.value = {
        show: true,
        success: true,
        message: 'NekoBooru restarted successfully.',
      }
      // The restart is complete once the health check succeeds. Runtime/model
      // diagnostics can be slow (or wait on a model process), so refresh them in
      // the background instead of leaving the Restart button permanently busy.
      restartBusy.value = false
      void Promise.allSettled([loadRuntimeStatus(), refreshAutoTagStatus()])
    } catch (e) {
      restartMessage.value = {
        show: true,
        success: false,
        message: 'Restart failed: ' + e.message,
      }
    } finally {
      restartBusy.value = false
    }
  }

  // The size of the download, when the installed AI software is older than this version asks for; else ''.
  const aiRuntimeUpdateSize = computed(() => {
    const { profile, outdated } = aiRuntimeInstalled.value
    return outdated && profile ? aiRuntimeProfileRows.value.find(({ id }) => id === profile)?.downloadSize || 'several GB' : ''
  })

  // `profile`: the one that is installed, to bring it up to date.
  async function startAiRuntimeInstall(profile = selectedAiRuntimeProfile.value) {
    aiRuntimeBusy.value = true
    aiRuntimeMessage.value = {
      show: true,
      success: true,
      message: 'Starting AI runtime install. Large CUDA wheels can take a while.',
    }
    try {
      aiRuntimeJob.value = await api.installAiRuntime(profile)
      if (aiRuntimeJob.value?.status === 'completed') {
        aiRuntimeBusy.value = false
        aiRuntimeMessage.value = {
          show: true,
          success: true,
          message: aiRuntimeJob.value.message || 'AI runtime is already installed.',
        }
        await Promise.all([loadRuntimeStatus(), refreshAutoTagStatus()])
        return
      }
      startAiRuntimePolling()
    } catch (e) {
      aiRuntimeBusy.value = false
      aiRuntimeMessage.value = {
        show: true,
        success: false,
        message: 'Failed to start AI runtime install: ' + e.message,
      }
    }
  }

  async function cancelAiRuntimeInstall() {
    try {
      aiRuntimeJob.value = await api.cancelAiRuntimeInstall()
      aiRuntimeMessage.value = {
        show: true,
        success: false,
        message: 'AI runtime install cancellation requested.',
      }
    } catch (e) {
      aiRuntimeMessage.value = {
        show: true,
        success: false,
        message: 'Failed to cancel AI runtime install: ' + e.message,
      }
    }
  }

  function startAiRuntimePolling() {
    if (aiRuntimePollTimer) clearInterval(aiRuntimePollTimer)
    aiRuntimePollTimer = setInterval(async () => {
      try {
        aiRuntimeJob.value = await api.getAiRuntimeInstallJob()
        aiRuntimeBusy.value = ['queued', 'running', 'cancelling'].includes(aiRuntimeJob.value?.status)
        if (!aiRuntimeBusy.value) {
          clearInterval(aiRuntimePollTimer)
          aiRuntimePollTimer = null
          const status = aiRuntimeJob.value?.status
          const ok = status === 'completed' || status === 'cancelled'
          aiRuntimeMessage.value = {
            show: true,
            success: ok,
            message: ok
              ? `AI runtime install ${status}.`
              : `AI runtime install failed: ${aiRuntimeJob.value?.error || 'open installer output for details'}`,
          }
          await Promise.all([loadRuntimeStatus(), refreshAutoTagStatus()])
        }
      } catch (e) {
        clearInterval(aiRuntimePollTimer)
        aiRuntimePollTimer = null
        aiRuntimeBusy.value = false
        aiRuntimeMessage.value = {
          show: true,
          success: false,
          message: 'Failed to poll AI runtime install: ' + e.message,
        }
      }
    }, 1500)
  }

  function applyUpdateStatus(result) {
    updateStatus.value = result || {}
    const raw = updateStatus.value.settings || {}
    updateSettings.value = {
      owner: raw.owner || 'm0nnnna',
      repo: raw.repo || 'NekoBooru',
      channel: raw.channel || 'stable',
      autoCheck: raw.autoCheck !== false,
      autoDownload: raw.autoDownload === true,
      includePrereleases: raw.includePrereleases === true,
    }
    markUpdateSaved()
  }

  async function loadUpdateStatus(auto = false) {
    try {
      applyUpdateStatus(await api.getUpdateStatus(auto))
    } catch (e) {
      updateMessage.value = {
        show: true,
        success: false,
        message: 'Failed to load update status: ' + e.message,
      }
    }
  }

  async function saveUpdateSettings() {
    updateBusy.value = true
    updateMessage.value.show = false
    try {
      applyUpdateStatus(await api.updateUpdateSettings({
        ...updateSettings.value,
        includePrereleases: updateSettings.value.channel === 'prerelease',
      }))
      updateMessage.value = {
        show: true,
        success: true,
        message: 'Update settings saved.',
      }
    } catch (e) {
      updateMessage.value = {
        show: true,
        success: false,
        message: 'Failed to save update settings: ' + e.message,
      }
    } finally {
      updateBusy.value = false
    }
  }

  async function checkForUpdates() {
    updateBusy.value = true
    updateMessage.value = {
      show: true,
      success: true,
      message: 'Checking GitHub Releases...',
    }
    try {
      applyUpdateStatus(await api.checkForUpdates())
      const check = updateStatus.value.lastCheck || {}
      updateMessage.value = {
        show: true,
        success: !check.error,
        message: check.message || 'Update check completed.',
      }
    } catch (e) {
      updateMessage.value = {
        show: true,
        success: false,
        message: 'Failed to check for updates: ' + e.message,
      }
    } finally {
      updateBusy.value = false
    }
  }

  async function recheckAiRuntime() {
    recheckingRuntime.value = true
    try {
      await refreshAutoTagStatus()
    } finally {
      recheckingRuntime.value = false
    }
  }

  onUnmounted(() => {
    if (aiRuntimePollTimer) clearInterval(aiRuntimePollTimer)
  })
  return {
    runtimeStatus,
    updateStatus,
    updateSettings,
    updateDirty,
    updateBusy,
    updateMessage,
    aiRuntimeProfiles,
    selectedAiRuntimeProfile,
    aiRuntimeJob,
    aiRuntimeBusy,
    aiRuntimeMessage,
    restartBusy,
    restartMessage,
    recheckingRuntime,
    runtimeAiSummary,
    runtimeToolSummary,
    aiRuntimeProfileRows,
    aiRuntimeInstallProgress,
    aiSetupCommand,
    loadRuntimeStatus,
    restartNekoBooru,
    startAiRuntimeInstall,
    updateAiRuntime: () => startAiRuntimeInstall(aiRuntimeInstalled.value.profile),
    aiRuntimeUpdateSize,
    cancelAiRuntimeInstall,
    startAiRuntimePolling,
    loadUpdateStatus,
    saveUpdateSettings,
    checkForUpdates,
    recheckAiRuntime,
  }
}
