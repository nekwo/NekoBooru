// The Bulk Library Job: estimate, preview / apply / direct-write jobs,
// polling, and the preview-suggestions dialog state.
import { computed, onUnmounted, ref } from 'vue'
import api from '../api/client'

export function useSettingsBulkJob({ autoTag, models, isAdmin }) {
  const { autoTagSettings, saveAutoTagSettings } = autoTag
  const { enabledModels } = models

  const autoTagMode = ref('lightly_tagged')
  const autoTagEstimate = ref(null)
  const autoTagJob = ref(null)
  const showPreviewModal = ref(false)
  const previewSuggestions = ref([])
  const previewLoading = ref(false)
  const bulkStatus = ref(null)
  let autoTagPollTimer = null

  const autoTagJobRunning = computed(() =>
    autoTagJob.value && ['queued', 'running', 'cancelling'].includes(autoTagJob.value.status)
  )

  const canViewPreview = computed(() =>
    !!autoTagJob.value?.dryRun && ['completed', 'cancelled', 'failed'].includes(autoTagJob.value.status)
  )

  const canApplyPreview = computed(() =>
    !!autoTagJob.value?.dryRun && autoTagJob.value.status === 'completed' && !autoTagJobRunning.value
  )

  const autoTagProgressPercent = computed(() => {
    if (!autoTagJob.value || !autoTagJob.value.total) return 0
    return Math.round((autoTagJob.value.processed / autoTagJob.value.total) * 100)
  })

  const bulkPipelineSummary = computed(() => {
    if (autoTagMode.value === 'everything') {
      return 'Runs every downloaded model on every post, ticked or not. It also sets safety ratings, copies tags from '
        + 'near-identical posts and saves the descriptions. Existing tags are kept. Count posts first to see which '
        + 'models will run. Without a graphics card this can take very long.'
    }
    const names = enabledModels.value.map((model) => model.name)
    if (!names.length) {
      return isAdmin.value
        ? 'No models are ticked under Models yet, so there is nothing to run.'
        : 'An admin has not chosen any models yet, so there is nothing to run.'
    }
    return `Runs ${names.join(', ')}.`
  })

  async function estimateAutoTags() {
    bulkStatus.value = null
    try {
      autoTagEstimate.value = await api.estimateAutoTagJob(autoTagMode.value)
    } catch (e) {
      bulkStatus.value = { show: true, success: false, message: 'Could not count the posts: ' + e.message }
    }
  }

  async function startAutoTagJob(dryRun) {
    if (!dryRun && !window.confirm('Tag posts without a preview? New tags and ratings are written as each post finishes, and there is no undo.')) return
    bulkStatus.value = null
    try {
      // Anyone can tag their own library; only admins can change what it is tagged with.
      if (isAdmin.value && !(await saveAutoTagSettings())) {
        bulkStatus.value = { show: true, success: false, message: 'Not started, because the AI settings could not be saved.' }
        return
      }
      previewSuggestions.value = []
      showPreviewModal.value = false
      autoTagJob.value = await api.createAutoTagJob({
        mode: autoTagMode.value,
        dryRun,
        settings: autoTagSettings.value,
      })
      startAutoTagPolling()
    } catch (e) {
      bulkStatus.value = { show: true, success: false, message: 'Could not start the job: ' + e.message }
    }
  }

  function startAutoTagPolling() {
    if (autoTagPollTimer) clearInterval(autoTagPollTimer)
    autoTagPollTimer = setInterval(async () => {
      if (!autoTagJob.value?.id) return
      try {
        autoTagJob.value = await api.getAutoTagJob(autoTagJob.value.id)
        if (!autoTagJobRunning.value && autoTagPollTimer) {
          clearInterval(autoTagPollTimer)
          autoTagPollTimer = null
        }
      } catch (e) {
        console.error('Failed to poll auto tag job:', e)
      }
    }, 1500)
  }

  async function cancelAutoTagJob() {
    if (!autoTagJob.value?.id) return
    try {
      autoTagJob.value = await api.cancelAutoTagJob(autoTagJob.value.id)
    } catch (e) {
      bulkStatus.value = { show: true, success: false, message: 'Could not cancel the job: ' + e.message }
    }
  }

  async function viewPreviewedJob() {
    if (!autoTagJob.value?.id) return

    showPreviewModal.value = true
    previewLoading.value = true

    try {
      previewSuggestions.value = await api.getAutoTagJobSuggestions(autoTagJob.value.id, {
        page: 1,
        limit: 100,
      })
    } catch (e) {
      bulkStatus.value = { show: true, success: false, message: 'Could not load the suggestions: ' + e.message }
    } finally {
      previewLoading.value = false
    }
  }

  async function applyPreviewedJob() {
    if (!autoTagJob.value?.id || !canApplyPreview.value) return

    bulkStatus.value = null
    try {
      const suggestions = previewSuggestions.value.length
        ? previewSuggestions.value
        : await api.getAutoTagJobSuggestions(autoTagJob.value.id, { page: 1, limit: 100 })
      const applicableSuggestions = suggestions.filter((suggestion) =>
        suggestion.status === 'suggested' && !suggestion.error
      )

      if (!applicableSuggestions.length) {
        bulkStatus.value = { show: true, success: false, message: 'There is nothing to apply. Review the suggestions to see skipped posts and errors.' }
        return
      }

      const result = await api.applyAutoTagJob(autoTagJob.value.id)
      bulkStatus.value = { show: true, success: true, message: `Applied ${result.applied} suggestion${result.applied === 1 ? '' : 's'}.` }
      autoTagJob.value = await api.getAutoTagJob(autoTagJob.value.id)
      if (showPreviewModal.value) {
        await viewPreviewedJob()
      }
    } catch (e) {
      bulkStatus.value = { show: true, success: false, message: 'Could not apply the suggestions: ' + e.message }
    }
  }
  onUnmounted(() => {
    if (autoTagPollTimer) clearInterval(autoTagPollTimer)
  })
  return {
    isAdmin,
    autoTagMode,
    autoTagEstimate,
    autoTagJob,
    showPreviewModal,
    previewSuggestions,
    previewLoading,
    bulkStatus,
    autoTagJobRunning,
    canViewPreview,
    canApplyPreview,
    autoTagProgressPercent,
    bulkPipelineSummary,
    estimateAutoTags,
    startAutoTagJob,
    startAutoTagPolling,
    cancelAutoTagJob,
    viewPreviewedJob,
    applyPreviewedJob,
  }
}
