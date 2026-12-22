// The post page's Media Optimizer: the review-first preview, and replacing or
// copying the post from it. The choices themselves are useOptimizeControls().
import { ref, computed } from 'vue'
import {
  OPTIMIZABLE_IMAGES,
  OPTIMIZABLE_VIDEOS,
  createOptimizeJobRunner,
  currentFileAsPreview,
  estimatedVideoBitrateKbps,
  mediaOptimizeSavings,
  optimizeGrowthExplanation,
  socialSizeLabel,
  useOptimizeControls,
} from '../../media'
import { formatFileSize } from '../../ui'

const NO_LIMIT = 'Set an image size, video size, or video bitrate first.'

export function usePostPageOptimize({ post, router, loadPost }) {
  const optimizeBusy = ref(false)
  const optimizeStatus = ref('')
  const optimizeStatusKind = ref('success')
  const optimizePreview = ref(null)
  const optimizePreviewOpen = ref(false)
  const showOptimizeConfirm = ref(false)
  const postOptimizeApplyMode = ref('replace')
  const optimizeJob = ref(null)
  const optimizeJobProgress = computed(() => Math.max(0, Math.min(100, Number(optimizeJob.value?.progress || 0))))
  const jobRunner = createOptimizeJobRunner((job) => {
    optimizeJob.value = job
    optimizeStatus.value = job.message || optimizeStatus.value
  })

  const postOptimizeExtension = computed(() => String(post.value?.extension || '').toLowerCase())
  const postOptimizeIsVideo = computed(() => OPTIMIZABLE_VIDEOS.includes(postOptimizeExtension.value))
  const postOptimizeIsImage = computed(() => OPTIMIZABLE_IMAGES.includes(postOptimizeExtension.value))
  const postCurrentMaxSide = computed(() => Math.max(Number(post.value?.width || 0), Number(post.value?.height || 0)))
  const postCurrentVideoBitrate = computed(() => estimatedVideoBitrateKbps(post.value))

  const controls = useOptimizeControls({
    source: {
      imageMaxSide: () => (postOptimizeIsImage.value ? postCurrentMaxSide.value : 0),
      videoMaxSide: () => (postOptimizeIsVideo.value ? postCurrentMaxSide.value : 0),
      videoBitrateKbps: () => postCurrentVideoBitrate.value,
    },
    nouns: { image: 'image', video: 'video' },
  })
  controls.onChange(() => {
    optimizePreview.value = null
    optimizePreviewOpen.value = false
  })

  const postOptimizeSourceResolution = computed(() => (
    post.value?.width && post.value?.height
      ? `${Number(post.value.width).toLocaleString()} × ${Number(post.value.height).toLocaleString()}`
      : 'Unknown dimensions'
  ))
  const postOptimizeTargetResolution = computed(() => {
    if (controls.isSocial.value) return 'Source dimensions within X limits'
    const side = postOptimizeIsVideo.value ? controls.videoMaxDimension.value : controls.imageMaxDimension.value
    return `${Number(side || 0).toLocaleString()}px maximum side`
  })
  const postOptimizeTargetDetail = computed(() => {
    if (postOptimizeIsVideo.value) {
      if (controls.isSocial.value) return 'MP4 · H.264 High · AAC-LC · ≤40 FPS'
      return `Quality-first encode · ${Number(controls.videoBitrateKbps.value || 0).toLocaleString()} kbps budget`
    }
    return `Image quality ${Number(controls.imageQuality.value || 0)} · metadata preserved where supported`
  })
  const optimizePreviewSavings = computed(() => mediaOptimizeSavings(
    optimizePreview.value?.oldSize,
    optimizePreview.value?.newSize,
  ))
  const optimizePreviewIsSocial = computed(() => (
    postOptimizeIsVideo.value &&
    (
      optimizePreview.value?.compatibility === 'social' ||
      (controls.isSocial.value && Boolean(optimizePreview.value))
    )
  ))
  const optimizePreviewCanApply = computed(() => (
    optimizePreview.value?.status === 'preview' &&
    Boolean(optimizePreview.value?.previewUrl) &&
    optimizePreviewSavings.value.after > 0 &&
    (
      optimizePreviewSavings.value.after < optimizePreviewSavings.value.before ||
      optimizePreviewIsSocial.value
    )
  ))
  const optimizePreviewAssessment = computed(() => {
    if (optimizePreviewIsSocial.value) {
      return optimizePreview.value?.status === 'preview'
        ? socialSizeLabel(optimizePreviewSavings.value)
        : 'Already X-compatible'
    }
    return optimizePreviewCanApply.value
      ? `${optimizePreviewSavings.value.percent}% smaller`
      : 'Original is already more efficient'
  })
  const optimizePreviewGrowthExplanation = computed(() => (
    optimizePreviewIsSocial.value && optimizePreviewSavings.value.increaseBytes > 0
      ? optimizeGrowthExplanation(optimizePreview.value)
      : ''
  ))
  const optimizePreviewStorageLabel = computed(() => (
    optimizePreviewSavings.value.increaseBytes > 0 ? 'Size increase' : 'Space saved'
  ))
  const optimizePreviewStorageBytes = computed(() => (
    optimizePreviewSavings.value.increaseBytes || optimizePreviewSavings.value.bytes
  ))
  const optimizePreviewDimensionSummary = computed(() => {
    if (!optimizePreview.value) return ''
    const oldDimensions = optimizePreview.value.oldWidth && optimizePreview.value.oldHeight
      ? `${optimizePreview.value.oldWidth} × ${optimizePreview.value.oldHeight}`
      : 'source dimensions'
    const newDimensions = optimizePreview.value.width && optimizePreview.value.height
      ? `${optimizePreview.value.width} × ${optimizePreview.value.height}`
      : 'optimized dimensions'
    return `${oldDimensions} → ${newDimensions}`
  })
  const postOptimizeState = computed(() => {
    if (optimizeStatusKind.value === 'error') return 'error'
    if (optimizeBusy.value) return 'running'
    if (optimizePreview.value) return 'ready'
    return 'idle'
  })
  const postOptimizeStateLabel = computed(() => ({
    error: 'Needs attention',
    running: 'Processing',
    ready: optimizePreviewCanApply.value ? 'Ready to set' : 'Preview ready',
    idle: 'Quality-first',
  }[postOptimizeState.value]))
  const showOptimizeJobCard = computed(() => Boolean(
    optimizeJob.value && (optimizeBusy.value || optimizeStatusKind.value === 'error')
  ))

  function setStatus(message, kind = 'success') {
    optimizeStatus.value = message
    optimizeStatusKind.value = kind
  }

  function runOptimizeJob(request) {
    optimizeStatus.value = 'Queued media optimization...'
    return jobRunner.run(request)
  }

  async function confirmOptimizeCurrentPost() {
    showOptimizeConfirm.value = false
    if (!post.value?.id || optimizeBusy.value) return
    const request = controls.requestFor([post.value.id])
    if (!request) return setStatus(NO_LIMIT, 'error')
    if (!optimizePreviewCanApply.value) {
      return setStatus('Preview must produce a valid reviewed output before Set can replace the original.', 'error')
    }
    request.applyMode = postOptimizeApplyMode.value
    request.previewIds = { [post.value.id]: optimizePreview.value?.previewId }
    optimizeBusy.value = true
    setStatus(postOptimizeApplyMode.value === 'create'
      ? 'Creating a new post from the exact reviewed preview...'
      : 'Applying the exact reviewed preview...')
    try {
      const result = await runOptimizeJob(request)
      optimizePreview.value = null
      optimizePreviewOpen.value = false
      const item = result.results?.[0]
      if (result.optimized) {
        if (item?.status === 'created' && item?.newPostId) {
          await router.push({ name: 'post', params: { id: item.newPostId } })
          return
        }
        await loadPost()
        setStatus(item?.compatibility === 'social'
          ? `Set X-compatible MP4 (${formatFileSize(item.newSize)}).`
          : item?.oldSize && item?.newSize
            ? `Optimized from ${formatFileSize(item.oldSize)} to ${formatFileSize(item.newSize)}.`
            : 'Post optimized.')
      } else if (result.skipped) {
        setStatus(item?.message || 'Post was already within the requested limits.')
      } else {
        setStatus(item?.message || 'Optimization failed.', 'error')
      }
    } catch (e) {
      setStatus(e.message || 'Optimization failed.', 'error')
    } finally {
      optimizeBusy.value = false
      optimizeJob.value = null
    }
  }

  async function previewCurrentPostOptimize() {
    if (!post.value?.id || optimizeBusy.value) return
    const request = controls.requestFor([post.value.id])
    if (!request) return setStatus(NO_LIMIT, 'error')
    optimizeBusy.value = true
    setStatus('Starting preview...')
    optimizePreview.value = null
    showOptimizeConfirm.value = false
    try {
      const result = await runOptimizeJob({ ...request, preview: true })
      const item = result.results?.[0]
      if (result.optimized && item) {
        optimizePreview.value = item
        optimizePreviewOpen.value = true
        const dimensions = item.width && item.height
          ? `, ${item.oldWidth || '?'} x ${item.oldHeight || '?'} -> ${item.width} x ${item.height}`
          : ''
        setStatus(`Preview: ${formatFileSize(item.oldSize)} -> ${formatFileSize(item.newSize)}${dimensions}.`)
      } else if (result.skipped) {
        optimizePreview.value = { ...item, ...currentFileAsPreview(post.value) }
        optimizePreviewOpen.value = true
        setStatus(`${item?.message || 'No smaller quality-preserving output was produced.'} Showing the current file; Preview will reopen it without processing again.`)
      } else {
        setStatus(item?.message || 'Preview failed.', 'error')
      }
    } catch (e) {
      setStatus(e.message || 'Preview failed.', 'error')
    } finally {
      optimizeBusy.value = false
      optimizeJob.value = null
    }
  }

  function openOrCreateOptimizePreview() {
    if (optimizePreview.value?.previewUrl) {
      optimizePreviewOpen.value = true
      return
    }
    previewCurrentPostOptimize()
  }

  function requestSetOptimizePreview() {
    if (!optimizePreviewCanApply.value) {
      setStatus('Set becomes available when Preview produces a smaller reviewed output.', 'error')
      return
    }
    showOptimizeConfirm.value = true
  }

  // Another post is on the page: nothing here is about it.
  function resetOptimize() {
    jobRunner.stop()
    optimizeBusy.value = false
    setStatus('')
    optimizePreview.value = null
    optimizePreviewOpen.value = false
    showOptimizeConfirm.value = false
    optimizeJob.value = null
  }

  return {
    controls,
    optimizeBusy,
    optimizeStatus,
    optimizeStatusKind,
    optimizePreview,
    optimizePreviewOpen,
    showOptimizeConfirm,
    postOptimizeApplyMode,
    optimizeJob,
    optimizeJobProgress,
    postCurrentVideoBitrate,
    postOptimizeIsVideo,
    postOptimizeIsImage,
    postOptimizeSourceResolution,
    postOptimizeTargetResolution,
    postOptimizeTargetDetail,
    optimizePreviewSavings,
    optimizePreviewIsSocial,
    optimizePreviewCanApply,
    optimizePreviewAssessment,
    optimizePreviewGrowthExplanation,
    optimizePreviewStorageLabel,
    optimizePreviewStorageBytes,
    optimizePreviewDimensionSummary,
    postOptimizeState,
    postOptimizeStateLabel,
    showOptimizeJobCard,
    confirmOptimizeCurrentPost,
    openOrCreateOptimizePreview,
    requestSetOptimizePreview,
    resetOptimize,
    stopOptimizePolling: jobRunner.stop,
  }
}
