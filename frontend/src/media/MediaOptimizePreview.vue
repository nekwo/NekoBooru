<template>
  <Teleport to="body">
    <div class="optimize-preview" role="dialog" aria-modal="true" aria-label="Optimized media preview">
      <MediaViewer :src="item.previewUrl" :alt="alt" :type="mediaKind(item.extension)" @close="$emit('close')" />
      <div class="optimize-preview-banner">
        <span>{{ title }}</span>
        <strong>{{ detail }}</strong>
      </div>
    </div>
  </Teleport>
</template>

<script setup>
import MediaViewer from './MediaViewer.vue'
import { mediaKind } from './mediaOptimize.js'

defineProps({
  // One result of a preview job, or currentFileAsPreview().
  item: { type: Object, required: true },
  alt: { type: String, required: true },
  title: { type: String, required: true },
  detail: { type: String, required: true },
})

defineEmits(['close'])
</script>

<style scoped>
.optimize-preview {
  position: fixed;
  inset: 0;
  z-index: 3000;
  width: 100vw;
  height: 100vh;
  height: 100dvh;
  overflow: hidden;
  background: #000;
}

.optimize-preview :deep(.media-viewer) {
  border-radius: 0;
  background: #000;
}

.optimize-preview-banner {
  position: fixed;
  top: 1rem;
  left: 1rem;
  z-index: 3010;
  display: grid;
  max-width: min(420px, calc(100vw - 6rem));
  gap: 0.1rem;
  padding: 0.65rem 0.8rem;
  border: 1px solid rgba(255, 255, 255, 0.2);
  border-radius: 0.6rem;
  background: rgba(8, 12, 18, 0.82);
  color: white;
  box-shadow: 0 12px 30px rgba(0, 0, 0, 0.35);
  backdrop-filter: blur(10px);
  pointer-events: none;
}

.optimize-preview-banner span {
  color: rgba(255, 255, 255, 0.65);
  font-size: 0.67rem;
  font-weight: 700;
  letter-spacing: 0.04em;
  text-transform: uppercase;
}

.optimize-preview-banner strong {
  font-size: 0.78rem;
}
</style>
