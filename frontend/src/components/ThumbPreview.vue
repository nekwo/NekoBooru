<template>
  <span
    class="preview-zone"
    aria-hidden="true"
    @pointerenter="onEnter"
    @pointermove="onMove"
    @pointerleave="close"
    @pointerdown="close"
  ></span>
  <Teleport v-if="box" to="body">
    <div class="thumb-preview" :style="boxStyle" aria-hidden="true">
      <img :src="thumbSrc" :referrerpolicy="referrerPolicy" alt="" />
      <img
        v-if="fullSrc && !fullFailed"
        :src="fullSrc"
        :referrerpolicy="referrerPolicy"
        alt=""
        @error="fullFailed = true"
      />
    </div>
  </Teleport>
</template>

<script setup>
import { computed, onBeforeUnmount, onDeactivated, ref } from 'vue'
import { placePreview } from '../utils/previewPlacement.js'

// The top right corner of a grid card: resting the mouse there shows the post
// enlarged above the cursor. The thumbnail shows at once and the sharper image
// paints over it as it loads. Clicks on the corner still reach the card.
const OPEN_DELAY_MS = 120

const props = defineProps({
  thumbSrc: { type: String, required: true },
  // A larger still or gif; null when there is none (videos).
  fullSrc: { type: String, default: null },
  ratio: { type: Number, default: null },
  referrerPolicy: { type: String, default: undefined },
})

const box = ref(null)
const fullFailed = ref(false)
const boxStyle = computed(() => Object.fromEntries(
  Object.entries(box.value || {}).map(([name, value]) => [name, `${value}px`]),
))
let pointer = null
let openTimer = null

function place() {
  box.value = placePreview({
    ...pointer,
    ratio: props.ratio || 1,
    viewportWidth: window.innerWidth,
    viewportHeight: window.innerHeight,
  })
}

function onEnter(e) {
  if (e.pointerType === 'touch') return
  close()
  pointer = { x: e.clientX, y: e.clientY }
  fullFailed.value = false
  openTimer = setTimeout(place, OPEN_DELAY_MS)
}

function onMove(e) {
  if (!pointer) return
  pointer = { x: e.clientX, y: e.clientY }
  if (box.value) place()
}

function close() {
  clearTimeout(openTimer)
  pointer = null
  box.value = null
}

onDeactivated(close)
onBeforeUnmount(close)
</script>

<style scoped>
.preview-zone {
  position: absolute;
  top: 0;
  right: 0;
  width: min(3.5rem, 50%);
  height: min(3.5rem, 50%);
  cursor: zoom-in;
}

.thumb-preview {
  position: fixed;
  z-index: 900;
  overflow: hidden;
  border-radius: 0.5rem;
  background: var(--bg-tertiary);
  box-shadow: 0 0 0 2px var(--accent), 0 12px 40px rgba(0, 0, 0, 0.5);
  pointer-events: none;
}

.thumb-preview img {
  position: absolute;
  inset: 0;
  width: 100%;
  height: 100%;
  object-fit: contain;
}
</style>
