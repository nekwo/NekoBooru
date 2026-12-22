import { ref, computed, watch, onUnmounted } from 'vue'
import { formatFileSize } from '../../ui'
import {
  OPTIMIZABLE_IMAGES,
  OPTIMIZABLE_VIDEOS,
  createOptimizeJobRunner,
  currentFileAsPreview,
  estimatedVideoBitrateKbps,
  mediaOptimizeSavings,
  socialSizeLabel,
  useOptimizeControls,
} from '../../media'

// "Media Optimizer" for the selection: profile + advanced overrides, a
// preview job that produces reviewable copies, and the confirmed apply step
// that replaces originals (or creates new posts) from those exact previews.

export function useBatchMediaOptimize({ selection, operations, browser }) {
  const { selectedIds, selectedItems } = selection
  const {
    busy,
    batchOperation,
    showMessage,
    beginBatchOperation,
    updateBatchOperation,
    completeBatchOperation,
    failBatchOperation,
  } = operations
  const { fetchPosts } = browser

  const batchOptimizePreview = ref(null)
  const batchOptimizeJob = ref(null)
  const batchOptimizeConfirmOpen = ref(false)
  const batchOptimizeApplyMode = ref('replace')
  const batchOptimizePreviewItem = ref(null)
  const jobRunner = createOptimizeJobRunner((job) => {
    batchOptimizeJob.value = job
    updateBatchOperation(job.message || 'Optimizing media.', job.progress || 2)
  })

  function largestSelectedMaxSide(extensions) {
    const allowed = new Set(extensions)
    return selectedItems.value.reduce((maxSide, post) => {
      if (!allowed.has(String(post.extension || '').toLowerCase())) return maxSide
      const side = Math.max(Number(post.width || 0), Number(post.height || 0))
      return Math.max(maxSide, side)
    }, 0)
  }

  function largestSelectedVideoBitrate() {
    return selectedItems.value.reduce((maxBitrate, post) => {
      if (!OPTIMIZABLE_VIDEOS.includes(String(post.extension || '').toLowerCase())) return maxBitrate
      return Math.max(maxBitrate, estimatedVideoBitrateKbps(post))
    }, 0)
  }

  const controls = useOptimizeControls({
    source: {
      imageMaxSide: () => largestSelectedMaxSide(OPTIMIZABLE_IMAGES),
      videoMaxSide: () => largestSelectedMaxSide(OPTIMIZABLE_VIDEOS),
      videoBitrateKbps: largestSelectedVideoBitrate,
    },
    nouns: { image: 'images', video: 'videos' },
  })
  const batchOptimizeIsSocial = computed(() => (
    controls.isSocial.value ||
    batchOptimizePreview.value?.socialCompatible === true
  ))
  const batchOptimizeInventory = computed(() => (
    selectedItems.value.reduce((summary, post) => {
      const extension = String(post.extension || '').toLowerCase()
      summary.total += 1
      summary.bytes += Number(post.fileSize || 0)
      if (OPTIMIZABLE_VIDEOS.includes(extension)) summary.videos += 1
      else if (OPTIMIZABLE_IMAGES.includes(extension)) summary.images += 1
      return summary
    }, { total: 0, images: 0, videos: 0, bytes: 0 })
  ))
  const batchOptimizePreviewSavings = computed(() => {
    const totals = (batchOptimizePreview.value?.results || []).reduce((summary, item) => {
      summary.before += Number(item.oldSize || 0)
      summary.after += Number(item.newSize || 0)
      return summary
    }, { before: 0, after: 0 })
    return mediaOptimizeSavings(totals.before, totals.after)
  })
  const batchOptimizePreviewChanges = computed(() => (
    (batchOptimizePreview.value?.results || []).filter((item) => item.status === 'preview')
  ))
  const batchOptimizeCanApply = computed(() => Number(batchOptimizePreview.value?.optimized || 0) > 0)
  const batchOptimizePreviewAssessment = computed(() => {
    if (batchOptimizeIsSocial.value) {
      if (!batchOptimizeCanApply.value) return 'No selected video required conversion'
      return socialSizeLabel(batchOptimizePreviewSavings.value)
    }
    return batchOptimizeCanApply.value
      ? `${batchOptimizePreviewSavings.value.percent}% storage reduction`
      : 'Originals are already more efficient'
  })
  const batchOptimizeState = computed(() => {
    if (batchOperation.value?.status === 'failed') return 'error'
    if (busy.value && batchOptimizeJob.value) return 'running'
    if (batchOptimizePreview.value) return 'ready'
    return 'idle'
  })
  const batchOptimizeStateLabel = computed(() => ({
    error: 'Needs attention',
    running: 'Processing',
    ready: 'Review ready',
    idle: 'Protected workflow',
  }[batchOptimizeState.value]))

  async function applyBatchMediaOptimize() {
    if (!selectedIds.value.length || busy.value) return
    const reviewedChanges = batchOptimizePreviewChanges.value
    const request = controls.requestFor(reviewedChanges.map((item) => item.postId))
    if (!request) {
      showMessage('Set an image size, video size, or video bitrate before optimizing.', 'error')
      return
    }
    if (!batchOptimizeCanApply.value) {
      showMessage('Preview must produce valid reviewed output before Set can replace original media.', 'error')
      return
    }
    request.applyMode = batchOptimizeApplyMode.value
    request.previewIds = Object.fromEntries(reviewedChanges.map((item) => [item.postId, item.previewId]))
    batchOptimizeConfirmOpen.value = false
    busy.value = true
    try {
      beginBatchOperation(
        batchOptimizeApplyMode.value === 'create' ? 'Creating reviewed post copies' : 'Setting reviewed media',
        batchOptimizeApplyMode.value === 'create'
          ? 'Creating new posts with copied tags, safety, and source metadata.'
          : 'Promoting exact preview files and regenerating thumbnails.',
        request.postIds.length,
      )
      const result = await jobRunner.run(request)
      batchOptimizePreview.value = null
      batchOptimizePreviewItem.value = null
      updateBatchOperation('Refreshing the current page with optimized media metadata.', 86)
      await fetchPosts()
      completeBatchOperation(
        batchOptimizeApplyMode.value === 'create'
          ? `Created ${result.optimized} post copy/copies, skipped ${result.skipped}, failed ${result.failed}.`
          : `Optimized ${result.optimized} post(s), skipped ${result.skipped}, failed ${result.failed}.`,
        result.processed,
      )
      showMessage(
        batchOptimizeApplyMode.value === 'create'
          ? `Created ${result.optimized} post copy/copies, skipped ${result.skipped}, failed ${result.failed}.`
          : `Optimized ${result.optimized} post(s), skipped ${result.skipped}, failed ${result.failed}.`,
        result.failed ? 'error' : 'success',
      )
    } catch (e) {
      failBatchOperation(e.message)
      showMessage(`Media optimize failed: ${e.message}`, 'error')
    } finally {
      busy.value = false
    }
  }

  async function confirmBatchMediaOptimize() {
    batchOptimizeConfirmOpen.value = false
    await applyBatchMediaOptimize()
  }

  function openBatchOptimizePreview(item) {
    if (!item?.previewUrl) return
    batchOptimizePreviewItem.value = item
  }

  function batchSourcePreviewFallback() {
    const first = selectedItems.value.find((item) => item?.contentUrl)
    if (!first) return null
    return { ...currentFileAsPreview(first), compatibility: batchOptimizeIsSocial.value ? 'social' : null }
  }

  function openOrCreateBatchOptimizePreview() {
    if (batchOptimizePreview.value) {
      const firstPreview = batchOptimizePreviewChanges.value[0] || batchSourcePreviewFallback()
      if (firstPreview?.previewUrl) {
        batchOptimizePreviewItem.value = firstPreview
        return
      }
    }
    previewBatchMediaOptimize()
  }

  async function previewBatchMediaOptimize() {
    if (!selectedIds.value.length || busy.value) return
    const request = controls.requestFor([...selectedIds.value])
    if (!request) {
      showMessage('Set an image size, video size, or video bitrate before previewing.', 'error')
      return
    }
    busy.value = true
    batchOptimizePreview.value = null
    batchOptimizeConfirmOpen.value = false
    batchOptimizePreviewItem.value = null
    try {
      beginBatchOperation('Previewing selected media optimization', 'Creating temporary optimized copies for review.', selectedIds.value.length)
      const result = await jobRunner.run({ ...request, preview: true })
      batchOptimizePreview.value = result
      batchOptimizePreviewItem.value = batchOptimizePreviewChanges.value[0] || batchSourcePreviewFallback()
      const oldBytes = (result.results || []).reduce((sum, item) => sum + Number(item.oldSize || 0), 0)
      const newBytes = (result.results || []).reduce((sum, item) => sum + Number(item.newSize || 0), 0)
      const sizeDetail = oldBytes && newBytes ? ` Estimated ${formatFileSize(oldBytes)} -> ${formatFileSize(newBytes)}.` : ''
      completeBatchOperation(
        `Preview ready: ${result.optimized} would change, ${result.skipped} skipped, ${result.failed} failed.${sizeDetail}`,
        result.processed,
      )
      showMessage(`Preview ready: ${result.optimized} would change, ${result.skipped} skipped, ${result.failed} failed.`)
    } catch (e) {
      failBatchOperation(e.message)
      showMessage(`Media optimize preview failed: ${e.message}`, 'error')
    } finally {
      busy.value = false
    }
  }

  function clearPreview() {
    batchOptimizePreview.value = null
    batchOptimizeConfirmOpen.value = false
    batchOptimizePreviewItem.value = null
  }

  controls.onChange(clearPreview)
  watch(() => selectedIds.value.join(','), () => {
    controls.refreshProfile()
    clearPreview()
  })

  onUnmounted(jobRunner.stop)

  return {
    controls,
    batchOptimizeIsSocial,
    batchOptimizeInventory,
    batchOptimizePreview,
    batchOptimizePreviewSavings,
    batchOptimizePreviewChanges,
    batchOptimizePreviewAssessment,
    batchOptimizeCanApply,
    batchOptimizeState,
    batchOptimizeStateLabel,
    batchOptimizeConfirmOpen,
    batchOptimizeApplyMode,
    batchOptimizePreviewItem,
    openBatchOptimizePreview,
    openOrCreateBatchOptimizePreview,
    confirmBatchMediaOptimize,
  }
}
