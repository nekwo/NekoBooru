<template>
  <section class="clip-editor card" aria-labelledby="clip-editor-title">
    <div class="clip-head">
      <div>
        <h2 id="clip-editor-title">Clip from video link</h2>
        <p>YouTube, Rumble, Odysee, or Reddit · precise preview · MP4 at X-ready or original quality</p>
      </div>
      <span v-if="provider" class="provider-badge">{{ provider }}</span>
    </div>

    <div class="source-grid" :class="{ 'no-range': !showRange }">
      <label class="source-url">
        Video URL
        <input ref="urlInput" v-model.trim="sourceUrl" type="url" placeholder="https://www.youtube.com/watch?v=…" :disabled="busy || restoring" />
      </label>
      <label v-if="showRange">
        Start
        <input v-model="startText" inputmode="decimal" placeholder="32:35" :disabled="busy || restoring" @blur="normalizeTimeInputs" />
      </label>
      <label v-if="showRange">
        End
        <input v-model="endText" inputmode="decimal" placeholder="33:10" :disabled="busy || restoring" @blur="normalizeTimeInputs" />
      </label>
      <button class="btn load-btn" :disabled="busy || restoring || !sourceUrl || (showRange && xTooLong)" :title="showRange && xTooLong ? TOO_LONG_FOR_X : undefined" @click="loadSelection">
        {{ !trim ? 'Download video' : job ? 'Load updated selection' : 'Load selection' }}
      </button>
    </div>
    <p v-if="xTooLong" class="too-long" role="status">{{ TOO_LONG_FOR_X }}</p>
    <div class="load-options">
      <label class="loop-toggle load-toggle trim-toggle">
        <input v-model="trim" type="checkbox" :disabled="busy || restoring" @change="rememberTrim" />
        Trim the video
        <span v-if="!trim">· off: {{ wholeProfile === 'original' ? 'downloads the whole video' : `saves up to the first ${X_LIMIT_MS / 1000}s, ready for X` }}</span>
      </label>
      <label class="quality-select" :title="longerThanX ? TOO_LONG_FOR_X : undefined">Quality
        <select v-model="quality" :disabled="busy || restoring">
          <option value="x-standard" :disabled="longerThanX" :title="longerThanX ? TOO_LONG_FOR_X : undefined">X-ready (up to 720p, 30 fps, {{ X_LIMIT_MS / 1000 }}s max)</option>
          <option value="original">Original ({{ originalLabel }}, full length)</option>
        </select>
      </label>
      <label v-if="trim" class="loop-toggle load-toggle range-toggle">
        <input v-model="useRange" type="checkbox" :disabled="busy || restoring" />
        Set start and end
        <span v-if="!useRange">· {{ renderProfile === 'original' ? 'loads the whole video' : `loads the first ${X_LIMIT_MS / 1000}s` }}; trim it in the preview</span>
      </label>
    </div>

    <div v-if="job?.source?.title" class="source-meta">
      <img v-if="job.source.thumbnail" :src="job.source.thumbnail" alt="" />
      <div>
        <strong>{{ job.source.title }}</strong>
        <span>{{ job.source.uploader || provider }} · {{ formatTimecode(job.source.durationMs, false) }}<template v-if="job.source.height"> · source {{ job.source.width }}×{{ job.source.height }}</template></span>
      </div>
    </div>

    <UploadJobProgress
      v-if="job"
      :job="job"
      actions
      @cancel="cancelJob"
      @retry="retryJob"
      @remove="removeJob"
    >
      <template v-if="job.error?.code === 'sign_in_needed'" #help>
        <div v-if="extension?.signIn" class="sign-in-offer">
          <button class="btn btn-sm" type="button" :disabled="askingToSignIn" @click="useBrowserSignIn">Use my browser’s sign-in</button>
          <span>The extension asks you first, in its own window. It is used for this one video and not saved.</span>
        </div>
        <div v-else-if="extension" class="sign-in-offer">
          <span v-if="extension.installed">The NekoBooru extension in this browser is an older version that can’t pass your sign-in on. Open chrome://extensions, press its reload button, then refresh this page. If this message comes back, the browser has it loaded from an older folder: remove it there and load the current one.</span>
          <span v-else>Being signed in to the site isn’t enough by itself: the NekoBooru browser extension has to pass your sign-in on, and it doesn’t answer on this page. Install it or switch it on, then refresh this page.</span>
          <button class="btn btn-sm" type="button" @click="refreshPage">Refresh this page</button>
        </div>
        <span v-if="signInNote" role="status">{{ signInNote }}</span>
      </template>
    </UploadJobProgress>

    <div v-if="sampleArtifact" class="precision-editor" tabindex="0" @keydown="handleEditorKey">
      <video
        ref="sampleVideo"
        :src="sampleArtifact.contentUrl"
        controls
        playsinline
        preload="metadata"
        @timeupdate="onTimeUpdate"
        @loadedmetadata="seekToIn"
      ></video>

      <div class="timeline" :style="timelineStyle" @click="seekTimeline">
        <img v-if="timelineArtifact" :src="timelineArtifact.contentUrl" alt="Timeline thumbnails" draggable="false" />
        <img v-if="waveformArtifact" :src="waveformArtifact.contentUrl" class="waveform" alt="Audio waveform" draggable="false" />
        <div class="selection-window" :style="selectionStyle"></div>
        <div class="playhead" :style="playheadStyle"></div>
      </div>

      <div class="range-controls">
        <label>
          In {{ formatTimecode(startMs) }}
          <input v-model.number="startMs" type="range" :min="contextStartMs" :max="Math.max(contextStartMs, endMs - 500)" step="1" aria-label="Clip start" @input="selectionChanged('start')" />
        </label>
        <label>
          Out {{ formatTimecode(endMs) }}
          <input v-model.number="endMs" type="range" :min="Math.min(contextEndMs, startMs + 500)" :max="contextEndMs" step="1" aria-label="Clip end" @input="selectionChanged('end')" />
        </label>
      </div>
      <div class="editor-toolbar">
        <button class="btn btn-secondary btn-sm" @click="seekToIn">Jump to in</button>
        <button class="btn btn-secondary btn-sm" @click="seekToOut">Jump to out</button>
        <label class="loop-toggle"><input v-model="loopSelection" type="checkbox" /> Loop selection</label>
        <span>{{ formatTimecode(currentSourceMs) }} / {{ formatTimecode(job.source.durationMs, false) }}</span>
        <span>Space play · ←/→ frame · Shift+←/→ 1s · I/O set points</span>
      </div>
      <div class="render-row">
        <button class="btn render-btn" :disabled="busy || selectionDirty || xTooLong" :title="xTooLong ? TOO_LONG_FOR_X : undefined" @click="renderClip">
          {{ selectionDirty ? 'Reload preview before rendering' : untrimmedOriginal ? 'Use full video as-is' : renderProfile === 'original' ? 'Render original-quality clip' : 'Render X-ready clip' }}
        </button>
      </div>
    </div>

    <div v-if="renderArtifact" class="final-review">
      <h3>Final review</h3>
      <video :src="renderArtifact.contentUrl" controls playsinline preload="metadata"></video>
      <div class="compliance-grid">
        <span class="pass">✓ {{ formatTimecode(Math.round((renderArtifact.duration || 0) * 1000)) }}</span>
        <span class="pass">✓ {{ renderArtifact.width }}×{{ renderArtifact.height }}</span>
        <span class="pass">✓ {{ renderArtifact.metadata.codec?.toUpperCase() }} / {{ renderArtifact.metadata.audioCodec?.toUpperCase() || 'silent' }} MP4</span>
        <span class="pass">✓ {{ formatBytes(renderArtifact.fileSize) }}</span>
        <span v-if="renderArtifact.metadata.pixelFormat === 'yuv420p'" class="pass">✓ Progressive YUV 4:2:0</span>
        <span v-if="renderArtifact.metadata.passthrough" class="pass">✓ Source streams, not re-encoded</span>
        <span v-if="renderArtifact.metadata.xCompatible !== false" class="pass">✓ Standard X duration limit</span>
        <span v-else class="pass">✓ Original quality · may exceed X's 720p preset</span>
      </div>
      <div class="review-actions">
        <a class="btn btn-secondary" :href="renderArtifact.downloadUrl">Download MP4</a>
        <button v-if="sampleArtifact" class="btn btn-secondary" @click="seekToIn">Adjust cut</button>
      </div>

      <div class="post-fields">
        <TagInput v-model="tags" placeholder="Add tags (comma separated)…" :disabled="busy" />
        <label>Rating
          <select v-model="safety" :disabled="busy">
            <option value="safe">Safe</option>
            <option value="sketchy">Sketchy</option>
            <option value="unsafe">Unsafe</option>
          </select>
        </label>
        <label>Source
          <input v-model="postSource" type="url" :disabled="busy" />
        </label>
        <label v-if="aiAllowed" class="loop-toggle"><input v-model="autoTag" type="checkbox" :disabled="busy" /> Auto-tag after publishing</label>
        <label v-if="aiAllowed && autoTag">AI profile
          <select v-model="autoTagProfile" :disabled="busy">
            <option value="anime">Anime / Booru</option>
            <option value="realistic">Realistic</option>
            <option value="custom">Custom</option>
          </select>
        </label>
      </div>
      <button class="btn publish-btn" :disabled="busy" @click="publishClip">Publish reviewed clip</button>
    </div>

    <div v-if="job?.resultPostId" class="published">
      <span>Clip published successfully.</span>
      <router-link class="btn" :to="`/post/${job.resultPostId}`">Open post #{{ job.resultPostId }}</router-link>
      <TaggingNote :post-id="job.resultPostId" />
    </div>
  </section>
</template>

<script setup>
import { computed, nextTick, onMounted, onUnmounted, ref, watch } from 'vue'
import api from '../api'
import { mayDo } from '../account'
import { TaggingNote, useTaggingStore, useUploadLibraryStore } from '../posts'
import { TagInput, useTagsStore } from '../tags'
import { askExtension, extensionAbilities, formatBytes, randomId } from '../ui'
import UploadJobProgress from './UploadJobProgress.vue'
import { clampSelection, formatTimecode, parseTimecode } from './timecode.js'

const STORAGE_KEY = 'nekobooru.remoteClipJob'
const TRIM_KEY = 'nekobooru.clipTrim'
const X_LIMIT_MS = 140_000
const TOO_LONG_FOR_X = `A video on X can be at most ${X_LIMIT_MS / 1000} seconds long. Shorten your selection, or choose original quality.`
const sourceUrl = ref('')
const startText = ref('0:00.000')
const endText = ref('0:30.000')
const startMs = ref(0)
const endMs = ref(30_000)
const useRange = ref(false)
const renderProfile = ref('x-standard')
// The quality of an untrimmed download; renderProfile belongs to the trim and preview flow.
const wholeProfile = ref('original')
// Off by default: most videos are wanted whole, and trimming costs a preview encode.
const trim = ref(localStorage.getItem(TRIM_KEY) === '1')
const job = ref(null)
const urlInput = ref(null)
const sampleVideo = ref(null)
const currentSourceMs = ref(0)
const loopSelection = ref(true)
const selectionDirty = ref(false)
const restoring = ref(true)
const tagsStore = useTagsStore()
const uploadLibrary = useUploadLibraryStore()
const tagging = useTaggingStore()
const tags = ref([])
const safety = ref('safe')
const postSource = ref('')
const autoTag = ref(false)
const aiAllowed = computed(() => mayDo('useAi'))
const autoTagProfile = ref('anime')
let events = null
// The job whose uploader tag was already offered, so a removed tag stays removed.
let uploaderTagJobId = null
let pollTimer = null

const quality = computed({
  get: () => (trim.value ? renderProfile.value : wholeProfile.value),
  set: value => { (trim.value ? renderProfile : wholeProfile).value = value },
})
const showRange = computed(() => useRange.value && trim.value)
// As it is typed, or cut in the preview. Without either, X-ready just stops at its limit.
const longerThanX = computed(() => {
  if (!trim.value || (!showRange.value && !sampleArtifact.value)) return false
  const start = showRange.value ? parseTimecode(startText.value) : startMs.value
  const end = showRange.value ? parseTimecode(endText.value) : endMs.value
  return start !== null && end !== null && end - start > X_LIMIT_MS
})
const xTooLong = computed(() => longerThanX.value && renderProfile.value !== 'original')
const busy = computed(() => ['probing', 'sampling', 'rendering', 'publishing'].includes(job.value?.status))
const provider = computed(() => job.value?.source?.provider || detectProvider(sourceUrl.value))
const artifact = role => job.value?.artifacts?.find(item => item.role === role)
const sampleArtifact = computed(() => artifact('sample'))
const timelineArtifact = computed(() => artifact('timeline'))
const waveformArtifact = computed(() => artifact('waveform'))
const renderArtifact = computed(() => artifact('render'))
// Original quality over the whole video keeps the downloaded streams instead of re-encoding.
const untrimmedOriginal = computed(() => renderProfile.value === 'original' && startMs.value === 0 && !!job.value?.source?.durationMs && endMs.value >= job.value.source.durationMs)
const originalLabel = computed(() => job.value?.source?.height ? `${job.value.source.width}×${job.value.source.height}` : 'source resolution')
const contextStartMs = computed(() => sampleArtifact.value?.metadata?.contextStartMs ?? startMs.value)
const contextEndMs = computed(() => sampleArtifact.value?.metadata?.contextEndMs ?? endMs.value)
const contextDurationMs = computed(() => Math.max(1, contextEndMs.value - contextStartMs.value))
const timelineStyle = computed(() => ({ '--selection-start': `${((startMs.value - contextStartMs.value) / contextDurationMs.value) * 100}%` }))
const selectionStyle = computed(() => ({ left: `${((startMs.value - contextStartMs.value) / contextDurationMs.value) * 100}%`, width: `${((endMs.value - startMs.value) / contextDurationMs.value) * 100}%` }))
const playheadStyle = computed(() => ({ left: `${Math.max(0, Math.min(100, ((currentSourceMs.value - contextStartMs.value) / contextDurationMs.value) * 100))}%` }))

function rememberTrim() {
  localStorage.setItem(TRIM_KEY, trim.value ? '1' : '0')
}

function detectProvider(value) {
  try {
    const host = new URL(value).hostname.toLowerCase()
    if (host === 'youtu.be' || host.endsWith('youtube.com')) return 'YouTube'
    if (host.endsWith('rumble.com')) return 'Rumble'
    if (host.endsWith('odysee.com') || host.endsWith('lbry.tv')) return 'Odysee'
    if (host === 'reddit.com' || host.endsWith('.reddit.com') || host === 'redd.it' || host.endsWith('.redd.it')) return 'Reddit'
  } catch {}
  return ''
}

function normalizeTimeInputs() {
  const parsedStart = parseTimecode(startText.value)
  const parsedEnd = parseTimecode(endText.value)
  if (parsedStart !== null) startMs.value = parsedStart
  if (parsedEnd !== null) endMs.value = parsedEnd
  const duration = job.value?.source?.durationMs
  if (duration) {
    // Too long for X is said, not cut off: see longerThanX.
    const clamped = clampSelection(startMs.value, endMs.value, duration, 500, Infinity)
    startMs.value = clamped.startMs
    endMs.value = clamped.endMs
  } else {
    startMs.value = Math.max(0, startMs.value)
    endMs.value = Math.max(0, endMs.value)
  }
  startText.value = formatTimecode(startMs.value)
  endText.value = formatTimecode(endMs.value)
}

// Without a typed range the backend runs from 0:00 to the end (within the X limit for that preset).
function clipLimitMs() {
  return renderProfile.value === 'original' ? Infinity : X_LIMIT_MS
}

function wholeVideoSelection() {
  const duration = job.value?.source?.durationMs
  return { startMs: 0, endMs: duration ? Math.min(duration, clipLimitMs()) : X_LIMIT_MS }
}

async function loadSelection() {
  if (showRange.value) normalizeTimeInputs()
  if (!detectProvider(sourceUrl.value)) {
    window.alert('Enter a YouTube, Rumble, Odysee, or Reddit video URL.')
    return
  }
  try {
    if (!job.value || !trim.value || job.value.source?.wholeVideo || job.value.sourceUrl !== sourceUrl.value || job.value.profile !== renderProfile.value || ['completed'].includes(job.value.status)) {
      if (job.value && !busy.value) await removeJob(false)
      const key = randomId()
      job.value = await api.createUploadJob({
        kind: 'remote_clip',
        sourceUrl: sourceUrl.value,
        ...(!trim.value
          ? { wholeVideo: true, profile: wholeProfile.value }
          : { selection: useRange.value ? { startMs: startMs.value, endMs: endMs.value } : { startMs: 0 }, profile: renderProfile.value }),
      }, key)
      localStorage.setItem(STORAGE_KEY, job.value.id)
      connectEvents(job.value.id)
    } else {
      const selection = useRange.value ? { startMs: startMs.value, endMs: endMs.value } : wholeVideoSelection()
      job.value = await api.sampleUploadJob(job.value.id, { ...selection, revision: job.value.revision })
      selectionDirty.value = false
    }
  } catch (error) {
    window.alert(error.message)
  }
}

async function renderClip() {
  try {
    job.value = await api.renderUploadJob(job.value.id, { revision: job.value.revision, profile: renderProfile.value })
  } catch (error) {
    window.alert(error.message)
  }
}

async function publishClip() {
  // What a tag picked from a booru suggestion is, so it is not filed as general.
  const tagMeta = tagsStore.tagMetadataFor(tags.value)
  try {
    job.value = await api.publishUploadJob(job.value.id, {
      artifactId: renderArtifact.value.id,
      revision: job.value.revision,
      tags: tags.value,
      tagCategories: tagMeta.categories,
      tagDisplayNames: tagMeta.displayNames,
      safety: safety.value,
      source: postSource.value || job.value.source?.canonicalUrl || sourceUrl.value,
      autoTag: aiAllowed.value && autoTag.value,
      tagAfterwards: aiAllowed.value && autoTag.value,
      autoTagProfile: aiAllowed.value && autoTag.value ? autoTagProfile.value : null,
      library: uploadLibrary.library,
    }, randomId())
  } catch (error) {
    window.alert(error.message)
  }
}

async function cancelJob() {
  job.value = await api.cancelUploadJob(job.value.id)
}

async function retryJob() {
  job.value = await api.retryUploadJob(job.value.id)
  connectEvents(job.value.id)
}

// What the extension here can do; null until it has been asked.
const extension = ref(null)
const askingToSignIn = ref(false)
const signInNote = ref('')

watch(() => job.value?.error?.code, async (code) => {
  signInNote.value = ''
  if (code === 'sign_in_needed') extension.value = await extensionAbilities({ timeoutMs: 2000 })
}, { immediate: true })

// The job is remembered, so it is still here afterwards.
function refreshPage() {
  window.location.reload()
}

async function useBrowserSignIn() {
  askingToSignIn.value = true
  try {
    // It sends the sign-in to the server itself, which then goes on with the job; this page never sees it.
    await askExtension('sign-in', { jobId: job.value.id }, { timeoutMs: 5000 })
    signInNote.value = 'Answer in the extension’s window. This page goes on by itself.'
    connectEvents(job.value.id)
  } catch (error) {
    signInNote.value = error.message
  } finally {
    askingToSignIn.value = false
  }
}

async function removeJob(clear = true) {
  if (!job.value) return
  const id = job.value.id
  disconnectEvents()
  await api.deleteUploadJob(id)
  if (clear) {
    job.value = null
    localStorage.removeItem(STORAGE_KEY)
  }
}

function connectEvents(id) {
  disconnectEvents()
  if ('EventSource' in window) {
    events = new EventSource(`/api/upload-jobs/${encodeURIComponent(id)}/events`)
    const receive = event => applySnapshot(JSON.parse(event.data))
    events.addEventListener('snapshot', receive)
    events.addEventListener('progress', receive)
    events.addEventListener('state', receive)
    events.addEventListener('error', event => {
      if (event.data) receive(event)
      else startPolling(id)
    })
    events.onerror = () => startPolling(id)
  } else startPolling(id)
}

function startPolling(id) {
  if (events) {
    events.close()
    events = null
  }
  if (pollTimer) return
  pollTimer = window.setInterval(async () => {
    try { applySnapshot(await api.getUploadJob(id)) } catch {}
  }, 1000)
}

function disconnectEvents() {
  if (events) events.close()
  if (pollTimer) clearInterval(pollTimer)
  events = null
  pollTimer = null
}

function applySnapshot(value) {
  if (!value) return
  const previousStatus = job.value?.status
  job.value = value
  localStorage.setItem(STORAGE_KEY, value.id)
  if (value.source?.canonicalUrl && !postSource.value) postSource.value = value.source.canonicalUrl
  if (value.source?.uploaderTag && uploaderTagJobId !== value.id) {
    uploaderTagJobId = value.id
    if (!tags.value.includes(value.source.uploaderTag)) tags.value = [...tags.value, value.source.uploaderTag]
  }
  if (value.selection && previousStatus !== 'sample_ready') {
    startMs.value = value.selection.startMs
    endMs.value = value.selection.endMs
    startText.value = formatTimecode(startMs.value)
    endText.value = formatTimecode(endMs.value)
  }
  if (value.status === 'sample_ready') selectionDirty.value = false
  if (['completed', 'failed', 'cancelled', 'interrupted', 'sample_ready', 'render_ready', 'awaiting_selection'].includes(value.status)) {
    if (value.status === 'completed') {
      disconnectEvents()
      tagging.follow(value.resultPostId, value.tagging)
    }
  }
}

function selectionChanged(handle) {
  const clamped = clampSelection(startMs.value, endMs.value, job.value.source.durationMs, 500, clipLimitMs())
  startMs.value = clamped.startMs
  endMs.value = clamped.endMs
  startText.value = formatTimecode(startMs.value)
  endText.value = formatTimecode(endMs.value)
  selectionDirty.value = startMs.value !== sampleArtifact.value?.metadata?.selectionStartMs || endMs.value !== sampleArtifact.value?.metadata?.selectionEndMs
  if (handle === 'start') seekToIn()
  else seekToOut()
}

function onTimeUpdate() {
  if (!sampleVideo.value) return
  currentSourceMs.value = contextStartMs.value + sampleVideo.value.currentTime * 1000
  if (loopSelection.value && currentSourceMs.value >= endMs.value) seekToIn()
}

function seekToIn() {
  nextTick(() => {
    if (sampleVideo.value) sampleVideo.value.currentTime = Math.max(0, (startMs.value - contextStartMs.value) / 1000)
  })
}

function seekToOut() {
  if (sampleVideo.value) sampleVideo.value.currentTime = Math.max(0, (endMs.value - contextStartMs.value) / 1000)
}

function seekTimeline(event) {
  if (!sampleVideo.value) return
  const rect = event.currentTarget.getBoundingClientRect()
  sampleVideo.value.currentTime = Math.max(0, Math.min(sampleVideo.value.duration, ((event.clientX - rect.left) / rect.width) * sampleVideo.value.duration))
}

function handleEditorKey(event) {
  if (!sampleVideo.value || ['INPUT', 'SELECT', 'BUTTON'].includes(event.target.tagName)) return
  if (event.code === 'Space') {
    event.preventDefault()
    sampleVideo.value.paused ? sampleVideo.value.play() : sampleVideo.value.pause()
  } else if (event.key === 'ArrowLeft' || event.key === 'ArrowRight') {
    event.preventDefault()
    const direction = event.key === 'ArrowRight' ? 1 : -1
    sampleVideo.value.currentTime = Math.max(0, Math.min(sampleVideo.value.duration, sampleVideo.value.currentTime + direction * (event.shiftKey ? 1 : 1 / 30)))
  } else if (event.key.toLowerCase() === 'i') {
    startMs.value = Math.min(endMs.value - 500, Math.round(currentSourceMs.value)); selectionChanged('start')
  } else if (event.key.toLowerCase() === 'o') {
    endMs.value = Math.max(startMs.value + 500, Math.round(currentSourceMs.value)); selectionChanged('end')
  }
}

function setUrl(value) {
  sourceUrl.value = value
  nextTick(() => urlInput.value?.focus())
}

defineExpose({ setUrl })

onMounted(async () => {
  const saved = localStorage.getItem(STORAGE_KEY)
  if (!saved) {
    restoring.value = false
    return
  }
  try {
    const restored = await api.getUploadJob(saved)
    applySnapshot(restored)
    sourceUrl.value = restored.sourceUrl || ''
    if (restored.profile === 'original') renderProfile.value = 'original'
    // A job still in progress keeps the controls it was started with.
    if (!['completed', 'failed', 'cancelled', 'interrupted'].includes(restored.status)) trim.value = !restored.source?.wholeVideo
    if (restored.source?.wholeVideo) wholeProfile.value = restored.profile
    // Or the next load would take the whole video.
    else useRange.value = Boolean(restored.selection)
    connectEvents(saved)
  } catch {
    localStorage.removeItem(STORAGE_KEY)
  } finally {
    restoring.value = false
  }
})
onUnmounted(disconnectEvents)
</script>

<style scoped>
.clip-editor { margin-bottom: 1.5rem; display: grid; gap: 1rem; }
.clip-head, .editor-toolbar, .review-actions, .published { display: flex; align-items: center; justify-content: space-between; gap: .75rem; flex-wrap: wrap; }
.clip-head p, .source-meta span, .editor-toolbar span { color: var(--text-secondary); font-size: .84rem; }
.provider-badge { padding: .25rem .65rem; border-radius: 999px; background: var(--accent-soft); color: var(--accent); font-weight: 700; text-transform: uppercase; font-size: .75rem; }
.source-grid { display: grid; grid-template-columns: minmax(0, 1fr) 8rem 8rem auto; gap: .75rem; align-items: end; }
.source-grid.no-range { grid-template-columns: minmax(0, 1fr) auto; }
.source-grid label { min-width: 0; }
.source-grid input { width: 100%; min-width: 0; }
.source-grid input, .quality-select select, .load-btn { height: 2.6rem; }
.load-toggle { min-height: 2.6rem; }
.too-long { margin: 0; color: var(--coral); font-size: .84rem; }
.sign-in-offer { display: flex; align-items: center; gap: .75rem; flex-wrap: wrap; }
.sign-in-offer span { flex: 1 1 16rem; }
.range-toggle, .trim-toggle { color: var(--text-secondary); font-size: .84rem; }
.load-options { display: flex; align-items: end; gap: .75rem 1.25rem; flex-wrap: wrap; }
.quality-select select { max-width: 100%; }
.quality-select { display: grid; gap: .35rem; min-width: 0; max-width: 100%; color: var(--text-secondary); font-size: .82rem; }
.source-grid label, .post-fields label, .range-controls label { display: grid; gap: .35rem; color: var(--text-secondary); font-size: .82rem; }
.source-meta { display: flex; gap: .75rem; align-items: center; }
.source-meta img { width: 96px; aspect-ratio: 16 / 9; object-fit: cover; border-radius: .5rem; }
.source-meta div { display: grid; }
.precision-editor, .final-review { display: grid; gap: .8rem; outline: none; }
video { display: block; width: 100%; max-height: 560px; background: #000; border-radius: .65rem; }
.timeline { position: relative; height: 128px; overflow: hidden; border-radius: .5rem; background: #08090a; cursor: crosshair; }
.timeline > img:first-child { width: 100%; height: 100%; object-fit: cover; opacity: .78; }
.timeline .waveform { position: absolute; inset: auto 0 0; width: 100%; height: 45%; object-fit: fill; opacity: .65; mix-blend-mode: screen; }
.selection-window { position: absolute; top: 0; bottom: 0; border: 2px solid var(--accent); background: rgba(106,173,222,.12); pointer-events: none; }
.playhead { position: absolute; top: 0; bottom: 0; width: 2px; background: white; box-shadow: 0 0 4px #000; pointer-events: none; }
.range-controls { display: grid; grid-template-columns: 1fr 1fr; gap: 1rem; }
.range-controls input { width: 100%; padding: 0; }
.loop-toggle { display: flex !important; grid-template-columns: auto 1fr; align-items: center; gap: .5rem; }
.render-btn, .publish-btn { justify-self: end; }
.render-row { display: flex; justify-content: flex-end; align-items: end; gap: .75rem; flex-wrap: wrap; }
.compliance-grid { display: grid; grid-template-columns: repeat(3, 1fr); gap: .5rem; }
.compliance-grid span { padding: .5rem; border-radius: .4rem; background: var(--success-soft); color: var(--success); font-size: .82rem; }
.post-fields { display: grid; gap: .75rem; }
.published { padding: 1rem; background: var(--success-soft); border-radius: .65rem; }
@media (max-width: 800px) {
  .source-grid { grid-template-columns: 1fr 1fr; }
  .source-url { grid-column: 1 / -1; }
  .load-btn { grid-column: 1 / -1; }
  .compliance-grid { grid-template-columns: 1fr 1fr; }
}
@media (max-width: 520px) {
  .range-controls, .compliance-grid { grid-template-columns: 1fr; }
  .timeline { height: 92px; }
}
</style>
