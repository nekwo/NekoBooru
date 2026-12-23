<template>
  <a
    :href="selectMode ? undefined : `/post/${post.id}`"
    class="post-card"
    :class="{ selectable: selectMode, selected }"
    :style="frameStyle"
    @click="onClick"
    @pointerdown="onPointerDown"
    @pointerup="clearHoldTimer"
    @pointercancel="clearHoldTimer"
    @pointerleave="clearHoldTimer"
    @pointerenter="onPointerEnter"
  >
    <div class="thumb-container">
      <img
        :src="post.thumbUrl"
        :alt="post.filename"
        :loading="first ? 'eager' : 'lazy'"
        :fetchpriority="first ? 'high' : undefined"
        decoding="async"
        @load="onImageLoad"
        @error="onImageError"
      />
      <div v-if="isVideo" class="badge video-badge">&#9658;</div>
      <div v-if="isGif" class="badge gif-badge">GIF</div>
      <div v-if="post.isFavorited" class="badge fav-badge">&#9829;</div>
      <div
        v-if="owner"
        class="badge owner-badge"
        :class="{ 'beside-type': isVideo || isGif }"
        role="img"
        :aria-label="owner"
        :title="owner"
      >
        {{ post.inServerLibrary ? 'Server library' : post.sharedBy }}
      </div>
      <div
        v-if="tagging && !selectMode"
        class="badge tagging-badge"
        :class="tagging.state"
        role="img"
        :aria-label="taggingText"
        :title="taggingText"
      >
        {{ tagging.state === 'failed' ? 'Not tagged' : 'Tagging' }}
      </div>
      <div v-if="selectMode" class="select-check" :class="{ on: selected }" aria-hidden="true">
        <span v-if="selected">&#10003;</span>
      </div>
      <ThumbPreview :thumb-src="post.thumbUrl" :full-src="isVideo ? null : post.contentUrl" :ratio="ratio" />
    </div>
  </a>
</template>

<script setup>
import { computed, onBeforeUnmount } from 'vue'
import { useRouter } from 'vue-router'
import { adderLabel, ownerLabel } from './origin.js'
import { usePostsStore } from './posts.js'
import { useTaggingStore } from './tagging.js'
import { useThumbFrame } from './useThumbFrame.js'
import ThumbPreview from './ThumbPreview.vue'

const props = defineProps({
  post: {
    type: Object,
    required: true,
  },
  selectMode: {
    type: Boolean,
    default: false,
  },
  selected: {
    type: Boolean,
    default: false,
  },
  // On the first screen: its picture is asked for ahead of the others.
  first: {
    type: Boolean,
    default: false,
  },
})

const emit = defineEmits(['toggle', 'hold-select', 'hover-post', 'picture-failed'])
const router = useRouter()
const { ratio, frameStyle, onThumbLoad } = useThumbFrame(() => props.post)

const owner = computed(() => [ownerLabel(props.post), adderLabel(props.post)].filter(Boolean).join(', '))
const isVideo = computed(() => ['.webm', '.mp4'].includes(props.post.extension))
const isGif = computed(() => props.post.extension === '.gif')
// While its AI tags are still coming, and when they did not come.
const tagging = computed(() => useTaggingStore().states[props.post.id])
const taggingText = computed(() => (tagging.value.state === 'failed'
  ? `The AI could not tag this post${tagging.value.message ? `: ${tagging.value.message}` : ''}`
  : 'AI tags are on their way'))
let holdTimer = null
let holdTriggered = false

function onClick(e) {
  if (holdTriggered) {
    e.preventDefault()
    holdTriggered = false
    return
  }
  // In select mode the card is a checkbox, not a link: swallow navigation and
  // toggle selection instead.
  if (props.selectMode) {
    e.preventDefault()
    emit('toggle', { id: props.post.id, shiftKey: e.shiftKey })
    return
  }
  if (e.defaultPrevented || e.metaKey || e.ctrlKey || e.shiftKey || e.altKey || e.button !== 0) {
    return
  }
  e.preventDefault()
  // Wherever this card is, its post page can open with what it shows.
  usePostsStore().rememberPost(props.post)
  router.push(`/post/${props.post.id}`)
}

function onPointerDown(e) {
  if (e.button != null && e.button !== 0) return
  clearHoldTimer()
  holdTriggered = false
  holdTimer = setTimeout(() => {
    holdTriggered = true
    emit('hold-select', props.post.id)
  }, 550)
}

function onPointerEnter() {
  if (props.selectMode) emit('hover-post', props.post.id)
}

function clearHoldTimer() {
  if (holdTimer) {
    clearTimeout(holdTimer)
    holdTimer = null
  }
}

onBeforeUnmount(clearHoldTimer)

// A new link can bring back a picture that had failed.
function onImageLoad(e) {
  e.target.style.opacity = ''
  onThumbLoad(e)
}

function onImageError(e) {
  e.target.style.opacity = '0.5'
  emit('picture-failed', props.post)
}
</script>

<style scoped>
.post-card {
  display: block;
  position: relative;
  background: var(--bg-secondary);
  border-radius: 0.75rem;
  overflow: hidden;
  transition: transform 0.2s, box-shadow 0.2s;
  /* Width and aspect ratio come from useThumbFrame. */
  place-self: center;
  content-visibility: auto;
}

.post-card:hover {
  transform: translateY(-4px) rotate(-0.5deg);
  box-shadow: 0 0 0 2px var(--accent), 0 8px 24px var(--shadow);
}

.post-card.selectable:hover {
  transform: none;
}

.post-card.selected {
  box-shadow: 0 0 0 4px var(--accent);
}

.select-check {
  position: absolute;
  top: 0.5rem;
  left: 0.5rem;
  width: 24px;
  height: 24px;
  border-radius: 50%;
  border: 2px solid white;
  background: rgba(0, 0, 0, 0.45);
  color: white;
  display: flex;
  align-items: center;
  justify-content: center;
  font-size: 0.85rem;
  font-weight: 700;
  box-shadow: 0 1px 4px rgba(0, 0, 0, 0.4);
}

.select-check.on {
  background: var(--accent);
  border-color: white;
}

.thumb-container {
  position: absolute;
  inset: 0;
  overflow: hidden;
  background: var(--bg-tertiary);
}

.thumb-container img {
  width: 100%;
  height: 100%;
  object-fit: contain;
}

.badge {
  position: absolute;
  padding: 0.25rem 0.5rem;
  font-size: 0.7rem;
  font-weight: 700;
  border-radius: 0.25rem;
  text-transform: uppercase;
}

.video-badge {
  bottom: 0.5rem;
  right: 0.5rem;
  background: rgba(0, 0, 0, 0.75);
  color: white;
  backdrop-filter: blur(4px);
}

.gif-badge {
  bottom: 0.5rem;
  right: 0.5rem;
  background: var(--success);
  color: white;
}

.owner-badge {
  bottom: 0.5rem;
  left: 0.5rem;
  display: -webkit-box;
  max-width: calc(100% - 1rem);
  overflow: hidden;
  -webkit-box-orient: vertical;
  -webkit-line-clamp: 2;
  background: rgba(0, 0, 0, 0.75);
  color: white;
  overflow-wrap: anywhere;
  text-transform: none;
  backdrop-filter: blur(4px);
}

/* Leaves the video or GIF badge its corner. */
.owner-badge.beside-type {
  max-width: calc(100% - 3.75rem);
}

.tagging-badge {
  top: 0.5rem;
  left: 0.5rem;
  background: rgba(0, 0, 0, 0.75);
  color: white;
  text-transform: none;
  backdrop-filter: blur(4px);
}

.tagging-badge.failed {
  background: var(--coral);
}

.fav-badge {
  top: 0.5rem;
  right: 0.5rem;
  background: var(--coral);
  color: white;
  font-size: 0.875rem;
}
</style>
