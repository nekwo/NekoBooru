// Upload queue state: queued files and remote artifacts, job polling,
// publishing, progress, and the page toasts.
import { ref, computed, reactive, watch } from 'vue'
import api from '../api'
import { rightsChanged, useTaggingStore, useUploadLibraryStore } from '../posts'
import { useTagsStore } from '../tags'
import { randomId } from '../ui'
import { jobErrorText } from './jobError.js'

export function getFileIcon(file) {
  if (file.type.startsWith('video/')) return '&#9658;'
  return '?'
}

export function isVideoUpload(upload) {
  const type = upload.file?.type || ''
  const name = upload.file?.name || ''
  return type.startsWith('video/') || /\.(mp4|webm)$/i.test(name)
}
// The entries of `map` for tags still on the upload: the user may have removed some.
export function pickFor(tags, map) {
  const picked = {}
  ;(tags || []).forEach((tag) => {
    if (map?.[tag]) picked[tag] = map[tag]
  })
  return picked
}

export function useUploadQueue({ autoTagUploads }) {
  const tagsStore = useTagsStore()
  const uploadLibrary = useUploadLibraryStore()
  const tagging = useTaggingStore()
  const uploads = ref([])
  const uploading = ref(false)
  const showSuccessToast = ref(false)
  const successMessage = ref('')
  const showWarningToast = ref(false)
  const warningMessage = ref('')
  let uploadIdCounter = 0
  function nextUploadId() {
    return ++uploadIdCounter
  }

  const uploadProgress = reactive({
    current: 0,
    total: 0,
    failed: 0,
    done: false
  })

  const pendingUploads = computed(() =>
    uploads.value.filter(u => !u.completed && !u.error).length
  )

  const progressPercent = computed(() => {
    if (uploadProgress.total === 0) return 0
    return Math.round((uploadProgress.current / uploadProgress.total) * 100)
  })

  function createQueueUpload(file) {
    return reactive({
      id: ++uploadIdCounter,
      file,
      tags: [],
      safety: 'safe',
      preview: null,
      previewObjectUrl: false,
      uploading: false,
      completed: false,
      error: null,
      aiTagging: false,
      aiProfile: '',
      aiStatus: '',
      aiError: false,
      aiPreviewed: false,
      job: null,
      artifactId: null,
      postId: null,
      // While its file goes up: gives that up.
      stop: null,
    })
  }

  // The job as the page shows it while the file goes up, which only the browser can tell.
  function showSending(upload, { sent = 0, waiting = false }) {
    const { size } = upload.file
    const percent = size ? Math.min(99, Math.round((sent / size) * 100)) : 1
    const message = waiting ? 'The connection is gone. The upload goes on by itself once it is back.' : 'Uploading local file'
    upload.job = {
      ...upload.job,
      status: 'uploading',
      message,
      canCancel: true,
      overallProgress: 10 + Math.round(percent * .8),
      metrics: { downloadedBytes: sent, totalBytes: size || null },
      stages: (upload.job.stages || []).map((stage) => {
        if (stage.id === 'transfer') return { ...stage, state: 'running', progress: percent, detail: message }
        return stage.id === 'validate' ? { ...stage, state: 'completed', progress: 100 } : stage
      }),
    }
  }

  // Leaves the upload with an artifact of its job. What the server has already (the AI
  // looked at it, or yt-dlp brought it) is not sent again.
  async function sendFile(upload) {
    const { file } = upload
    const job = await api.createUploadJob({
      kind: 'local',
      filename: file.name,
      size: file.size,
      mimeType: file.type,
    }, randomId())
    upload.job = job
    const stop = new AbortController()
    upload.stop = () => stop.abort()
    let sent = 0
    const how = {
      signal: stop.signal,
      onProgress: (bytes) => {
        sent = bytes
        showSending(upload, { sent })
      },
      onWaiting: (waiting) => showSending(upload, { sent, waiting }),
    }
    try {
      upload.job = upload.token
        ? await api.uploadJobContentFrom(job.id, upload.token)
        : await api.uploadJobContent(job.id, file, how)
      upload.token = null
      upload.artifactId = upload.job.artifacts.find((item) => item.role === 'source')?.id
      if (!upload.artifactId) throw new Error('Local upload completed without an artifact.')
    } catch (error) {
      // Trying again makes another job.
      upload.job = null
      api.deleteUploadJob(job.id).catch(() => {})
      throw error
    } finally {
      upload.stop = null
    }
  }

  // Asked again for as long as the server is not reachable: the job goes on without us.
  async function askAbout(jobId) {
    for (;;) {
      try {
        return await api.getUploadJob(jobId)
      } catch (error) {
        if (error.kind !== 'network') throw error
        await new Promise((resolve) => setTimeout(resolve, 3000))
      }
    }
  }

  async function waitForReady(upload, jobId) {
    while (true) {
      const current = await askAbout(jobId)
      upload.job = current
      if (['content_ready', 'sample_ready', 'render_ready', 'completed'].includes(current.status)) return current
      if (['failed', 'cancelled', 'interrupted'].includes(current.status)) {
        throw new Error(jobErrorText(current))
      }
      await new Promise(resolve => setTimeout(resolve, 500))
    }
  }

  // Waits until the server has fetched what the upload's link leads to, and shows it. A link can
  // bring several files: each gets an entry then.
  async function followImport(upload) {
    upload.uploading = true
    try {
      const ready = await waitForReady(upload, upload.job.id)
      const files = ready.artifacts.filter((item) => item.role === 'source')
      if (!files.length) throw new Error('The link brought no file.')
      const tags = [...new Set([...upload.tags, ...(ready.source?.tags || [])])]
      const brought = files.map((artifact, index) => Object.assign(index ? createQueueUpload(null) : upload, {
        job: ready,
        tags: [...tags],
        safety: upload.safety,
        source: ready.source?.canonicalUrl || ready.sourceUrl,
        file: { name: artifact.filename, size: artifact.fileSize, type: artifact.mimeType },
        preview: artifact.contentUrl,
        artifactId: artifact.id,
      }))
      const index = uploads.value.findIndex((item) => item.id === upload.id)
      if (index !== -1) uploads.value.splice(index, 1, ...brought)
      return brought
    } finally {
      upload.uploading = false
    }
  }

  async function waitForPublished(upload, jobId, artifactId) {
    while (true) {
      const current = await askAbout(jobId)
      upload.job = current
      const artifact = current.artifacts?.find(item => item.id === artifactId)
      if (artifact?.metadata?.resultPostId) return artifact.metadata.resultPostId
      if (current.status === 'completed' && current.resultPostId) return current.resultPostId
      if (['failed', 'cancelled', 'interrupted'].includes(current.status)) {
        throw new Error(jobErrorText(current))
      }
      await new Promise(resolve => setTimeout(resolve, 500))
    }
  }

  async function cancelQueueJob(upload) {
    if (upload.stop) upload.stop()
    else if (upload.job?.id) upload.job = await api.cancelUploadJob(upload.job.id)
  }

  // A file of this computer from the start; what the server has of a large one is not sent twice.
  async function tryAgain(upload) {
    if (uploading.value) return
    if (upload.job?.id) api.deleteUploadJob(upload.job.id).catch(() => {})
    Object.assign(upload, { error: null, job: null, artifactId: null, token: null })
    await uploadAll([upload])
  }

  async function retryQueueJob(upload) {
    if (!upload.job?.id) return
    upload.error = null
    try {
      upload.job = await api.retryUploadJob(upload.job.id)
      // A file that could not be saved is there still, and waits for "Upload All".
      if (upload.job.status !== 'content_ready') await followImport(upload)
    } catch (error) {
      upload.error = error.message
    }
  }

  async function removeQueueJob(upload) {
    if (upload.job?.id) await api.deleteUploadJob(upload.job.id)
    const index = uploads.value.findIndex(item => item.id === upload.id)
    if (index !== -1) removeUpload(index)
  }

  function addFiles(files) {
    for (const file of files) {
      const upload = createQueueUpload(file)

      // Generate preview for images and videos.
      if (file.type.startsWith('image/')) {
        const reader = new FileReader()
        reader.onload = (e) => {
          upload.preview = e.target.result
        }
        reader.readAsDataURL(file)
      } else if (file.type.startsWith('video/')) {
        upload.preview = URL.createObjectURL(file)
        upload.previewObjectUrl = true
      }

      uploads.value.push(upload)
    }
  }

  function removeUpload(index) {
    const [removed] = uploads.value.splice(index, 1)
    revokeUploadPreviews([removed])
  }

  function clearAll() {
    revokeUploadPreviews(uploads.value)
    uploads.value = []
    uploadProgress.total = 0
    uploadProgress.current = 0
    uploadProgress.done = false
  }

  function revokeUploadPreviews(items) {
    for (const upload of items || []) {
      if (upload?.previewObjectUrl && upload.preview) {
        URL.revokeObjectURL(upload.preview)
        upload.previewObjectUrl = false
      }
    }
  }

  let toastTimer = null
  let warningTimer = null

  function showToast(message) {
    successMessage.value = message
    showSuccessToast.value = true
    clearTimeout(toastTimer)
    toastTimer = setTimeout(() => {
      showSuccessToast.value = false
    }, 3000)
  }

  function showWarning(message) {
    warningMessage.value = message
    showWarningToast.value = true
    clearTimeout(warningTimer)
    warningTimer = setTimeout(() => {
      showWarningToast.value = false
    }, 5000)
  }

  watch(() => tagging.tagged, (post) => {
    for (const upload of uploads.value) if (post && upload.postId === post.id) upload.tags = post.tags
  }, { flush: 'sync' })

  // Saved at once, with the AI's tags to follow: nobody waits for a model here.
  function aiTags(upload) {
    const autoTag = autoTagUploads.value && !upload.aiPreviewed
    return autoTag ? { autoTag, tagAfterwards: true } : { autoTag }
  }

  function tagMetadata(upload) {
    const meta = tagsStore.tagMetadataFor(upload.tags)
    // The library's own metadata wins; the AI preview fills in tags it has never seen.
    return {
      tagCategories: { ...pickFor(upload.tags, upload.aiCategories), ...meta.categories },
      tagDisplayNames: { ...pickFor(upload.tags, upload.aiDisplayNames), ...meta.displayNames },
    }
  }

  async function uploadAll(chosen = uploads.value) {
    uploading.value = true

    const pending = chosen.filter(u => !u.completed && !u.error && !u.uploading)
    uploadProgress.total = pending.length
    uploadProgress.current = 0
    uploadProgress.failed = 0
    uploadProgress.done = false

    let successCount = 0
    // As shown when the button was pressed, for the whole queue.
    const library = uploadLibrary.library

    for (const upload of pending) {
      upload.uploading = true
      uploadProgress.current++

      try {
        if (!upload.artifactId) await sendFile(upload)
        upload.job = await api.publishUploadJob(upload.job.id, {
          artifactId: upload.artifactId,
          revision: upload.job.revision,
          tags: upload.tags,
          safety: upload.safety,
          source: upload.source || upload.job.source?.canonicalUrl || null,
          ...aiTags(upload),
          library,
          ...tagMetadata(upload),
        }, randomId())
        upload.postId = await waitForPublished(upload, upload.job.id, upload.artifactId)

        upload.completed = true
        tagging.follow(upload.postId, upload.job.tagging)
        successCount++

      } catch (e) {
        // Where these may go has changed: the rest waits for another look, too.
        if (rightsChanged(e.detail)) {
          showWarning(e.message)
          uploadProgress.total = 0
          break
        }
        upload.error = e.message
        uploadProgress.failed++
      } finally {
        upload.uploading = false
      }
    }

    uploading.value = false
    uploadProgress.done = uploadProgress.total > 0

    if (successCount > 0) {
      showToast(`Successfully uploaded ${successCount} file${successCount > 1 ? 's' : ''}!`)
    }

    // Clear progress after a delay; what went wrong stays to be read.
    setTimeout(() => {
      if (uploadProgress.done && !uploadProgress.failed) {
        uploadProgress.total = 0
        uploadProgress.current = 0
        uploadProgress.done = false
      }
    }, 3000)
  }
  return {
    uploads,
    uploading,
    uploadProgress,
    pendingUploads,
    progressPercent,
    showSuccessToast,
    successMessage,
    showWarningToast,
    warningMessage,
    showToast,
    showWarning,
    getFileIcon,
    isVideoUpload,
    nextUploadId,
    createQueueUpload,
    followImport,
    cancelQueueJob,
    retryQueueJob,
    tryAgain,
    removeQueueJob,
    addFiles,
    removeUpload,
    clearAll,
    revokeUploadPreviews,
    uploadAll,
  }
}
