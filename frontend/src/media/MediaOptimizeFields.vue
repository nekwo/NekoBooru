<template>
  <details class="optimize-fields">
    <summary>
      <span>Advanced controls</span>
      <small>{{ hint }}</small>
    </summary>
    <div class="optimize-fields-grid" :class="{ wide }">
      <template v-if="images">
        <label>
          Image target
          <select v-model="imagePreset" @change="applyImagePreset">
            <option v-for="option in imagePresetOptions" :key="option.value" :value="option.value">{{ option.label }}</option>
          </select>
        </label>
        <label>
          Image quality
          <input type="number" min="1" max="100" step="1" v-model.number="imageQuality" @input="markCustom" />
        </label>
      </template>
      <template v-if="videos">
        <label>
          Video target
          <select v-model="videoPreset" @change="applyVideoPreset">
            <option v-for="option in videoPresetOptions" :key="option.value" :value="option.value">{{ option.label }}</option>
          </select>
        </label>
        <label>
          Video quality budget
          <select v-model="videoBitratePreset" @change="applyVideoBitratePreset">
            <option v-for="option in videoBitratePresetOptions" :key="option.value" :value="option.value">{{ option.label }}</option>
          </select>
        </label>
      </template>
      <label v-if="images && imagePreset === 'custom'">
        Custom image max side
        <input type="number" min="64" max="8192" step="16" v-model.number="imageMaxDimension" @input="markCustom" />
      </label>
      <label v-if="videos && videoPreset === 'custom'">
        Custom video max side
        <input type="number" min="64" max="8192" step="16" v-model.number="videoMaxDimension" @input="markCustom" />
      </label>
      <label v-if="videos && videoBitratePreset === 'custom'">
        Custom video budget (kbps)
        <input type="number" min="64" max="50000" step="64" v-model.number="videoBitrateKbps" @input="markCustom" />
      </label>
    </div>
  </details>
</template>

<script setup>
const props = defineProps({
  // The object returned by useOptimizeControls().
  controls: { type: Object, required: true },
  hint: { type: String, required: true },
  images: { type: Boolean, default: true },
  videos: { type: Boolean, default: true },
  // Several fields per row; otherwise one below the other.
  wide: { type: Boolean, default: false },
})

const {
  imagePreset,
  imagePresetOptions,
  imageQuality,
  imageMaxDimension,
  videoPreset,
  videoPresetOptions,
  videoMaxDimension,
  videoBitratePreset,
  videoBitratePresetOptions,
  videoBitrateKbps,
  applyImagePreset,
  applyVideoPreset,
  applyVideoBitratePreset,
  markCustom,
} = props.controls
</script>

<style scoped>
.optimize-fields {
  border: 1px solid var(--border);
  border-radius: 0.6rem;
  background: rgba(0, 0, 0, 0.06);
}

.optimize-fields > summary {
  cursor: pointer;
  list-style: none;
  display: flex;
  flex-direction: column;
  gap: 0.25rem;
  padding: 0.65rem;
}

.optimize-fields > summary::-webkit-details-marker {
  display: none;
}

.optimize-fields > summary span {
  color: var(--text-primary);
  font-size: 0.8rem;
  font-weight: 700;
}

.optimize-fields > summary small {
  color: var(--text-secondary);
  font-size: 0.68rem;
}

.optimize-fields-grid {
  display: grid;
  grid-template-columns: minmax(0, 1fr);
  gap: 0.55rem;
  padding: 0 0.65rem 0.65rem;
}

.optimize-fields-grid.wide {
  grid-template-columns: repeat(auto-fit, minmax(180px, 1fr));
}

.optimize-fields-grid label {
  display: flex;
  flex-direction: column;
  gap: 0.3rem;
  color: var(--text-secondary);
  font-size: 0.8rem;
}

.optimize-fields-grid input,
.optimize-fields-grid select {
  min-width: 0;
  width: 100%;
  color: var(--text-primary);
}
</style>
