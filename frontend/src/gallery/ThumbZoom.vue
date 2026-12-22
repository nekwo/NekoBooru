<template>
  <div class="thumb-zoom" role="group" aria-label="Thumbnail size">
    <button type="button" title="Smaller thumbnails" aria-label="Smaller thumbnails" :disabled="!canZoomOut" @click="$emit('zoom-out')">&minus;</button>
    <button type="button" class="zoom-level" title="Reset thumbnail size" :aria-label="`Thumbnail size ${percent}%, reset`" @click="$emit('reset')">{{ percent }}%</button>
    <button type="button" title="Larger thumbnails" aria-label="Larger thumbnails" :disabled="!canZoomIn" @click="$emit('zoom-in')">+</button>
  </div>
</template>

<script setup>
defineProps({
  percent: { type: Number, required: true },
  canZoomIn: { type: Boolean, default: true },
  canZoomOut: { type: Boolean, default: true },
})

defineEmits(['zoom-in', 'zoom-out', 'reset'])
</script>

<style scoped>
.thumb-zoom {
  display: inline-flex;
  align-self: stretch;
  min-height: 2.25rem;
  border: 1px solid var(--border);
  border-radius: 0.5rem;
  background: var(--bg-secondary);
  overflow: hidden;
}

.thumb-zoom button {
  min-width: 2.25rem;
  border: none;
  background: transparent;
  color: var(--text-primary);
  font: inherit;
  font-size: 1.1rem;
  cursor: pointer;
}

.thumb-zoom .zoom-level {
  min-width: 3.25rem;
  color: var(--text-secondary);
  font-size: 0.85rem;
  font-variant-numeric: tabular-nums;
}

.thumb-zoom button:hover:not(:disabled) {
  background: var(--bg-tertiary);
}

.thumb-zoom button:focus-visible {
  outline: 2px solid var(--accent);
  outline-offset: -2px;
}

.thumb-zoom button:disabled {
  opacity: 0.35;
  cursor: default;
}

@media (max-width: 480px) {
  .thumb-zoom {
    align-self: center;
  }
}
</style>
