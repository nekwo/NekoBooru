<template>
  <div class="modal-overlay" @click.self="$emit('close')">
    <div class="modal optimize-confirm" role="dialog" aria-modal="true" aria-labelledby="optimize-confirm-title">
      <div class="optimize-confirm-heading">
        <span class="optimize-confirm-mark" aria-hidden="true">!</span>
        <div>
          <h2 id="optimize-confirm-title">{{ choice.title }}</h2>
          <p>{{ intro }} No second encode is performed.</p>
        </div>
      </div>
      <div class="optimize-apply-mode" role="radiogroup" aria-label="Reviewed media destination">
        <label v-for="(option, mode) in modes" :key="mode" :class="{ active: applyMode === mode }">
          <input v-model="applyMode" type="radio" :value="mode" />
          <span>
            <strong>{{ option.label }}</strong>
            <small>{{ option.description }}</small>
          </span>
        </label>
      </div>
      <div class="optimize-confirm-impact">
        <div>
          <span>Current</span>
          <strong>{{ formatFileSize(savings.before) }}</strong>
        </div>
        <div>
          <span>Reviewed output</span>
          <strong>{{ formatFileSize(savings.after) }}</strong>
        </div>
        <div class="positive">
          <span>{{ social ? 'Storage change' : 'Storage reduction' }}</span>
          <strong>{{ storageChangeLabel(savings) }}</strong>
        </div>
      </div>
      <div class="optimize-confirm-note">{{ choice.note }}</div>
      <div class="modal-actions">
        <button type="button" class="btn btn-secondary" :disabled="busy" @click="$emit('close')">Cancel</button>
        <button
          type="button"
          class="btn"
          :class="{ 'btn-danger': applyMode === 'replace' }"
          :disabled="busy"
          @click="$emit('confirm')"
        >
          {{ busy ? 'Applying...' : choice.action }}
        </button>
      </div>
    </div>
  </div>
</template>

<script setup>
import { computed } from 'vue'
import { formatFileSize } from '../ui'
import { storageChangeLabel } from './mediaOptimize.js'

const props = defineProps({
  intro: { type: String, required: true },
  // The wording per choice: { replace, create }, each with a title, label,
  // description, note and action.
  modes: { type: Object, required: true },
  // From mediaOptimizeSavings().
  savings: { type: Object, required: true },
  social: { type: Boolean, default: false },
  busy: { type: Boolean, default: false },
})

defineEmits(['close', 'confirm'])

const applyMode = defineModel('applyMode', { type: String, required: true })
const choice = computed(() => props.modes[applyMode.value])
</script>

<style scoped src="../ui/modal.css"></style>

<style scoped>
.optimize-confirm-heading {
  display: grid;
  grid-template-columns: auto minmax(0, 1fr);
  gap: 0.8rem;
  align-items: flex-start;
}

.optimize-confirm-heading h2 {
  margin: 0;
  font-size: 1.05rem;
}

.optimize-confirm-heading p {
  margin-top: 0.25rem;
  color: var(--text-secondary);
  font-size: 0.82rem;
  line-height: 1.45;
}

.optimize-confirm-mark {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 34px;
  height: 34px;
  border-radius: 50%;
  background: var(--coral-soft);
  color: var(--coral);
  font-weight: 900;
}

.optimize-confirm-impact {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: 0.45rem;
  margin-top: 1rem;
}

.optimize-confirm-impact > div {
  display: grid;
  min-width: 0;
  gap: 0.12rem;
  padding: 0.5rem;
  border: 1px solid var(--border);
  border-radius: 0.5rem;
  background: color-mix(in srgb, var(--bg-primary) 72%, transparent);
}

.optimize-confirm-impact span {
  color: var(--text-secondary);
  font-size: 0.65rem;
  font-weight: 700;
  letter-spacing: 0.04em;
  text-transform: uppercase;
}

.optimize-confirm-impact strong {
  min-width: 0;
  overflow: hidden;
  color: var(--text-primary);
  font-size: 0.77rem;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.optimize-confirm-impact .positive {
  border-color: rgba(129, 178, 154, 0.55);
  background: var(--success-soft);
}

.optimize-confirm-impact .positive strong {
  color: var(--success);
}

.optimize-apply-mode {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 0.6rem;
  margin-top: 1rem;
}

.optimize-apply-mode label {
  display: grid;
  grid-template-columns: auto minmax(0, 1fr);
  align-items: flex-start;
  gap: 0.55rem;
  padding: 0.7rem;
  border: 1px solid var(--border);
  border-radius: 0.6rem;
  background: var(--bg-secondary);
  cursor: pointer;
}

.optimize-apply-mode label.active {
  border-color: var(--accent);
  background: var(--accent-soft);
  box-shadow: 0 0 0 1px var(--accent);
}

.optimize-apply-mode input {
  margin-top: 0.2rem;
}

.optimize-apply-mode span {
  display: grid;
  gap: 0.2rem;
}

.optimize-apply-mode strong {
  color: var(--text-primary);
  font-size: 0.8rem;
}

.optimize-apply-mode small {
  color: var(--text-secondary);
  font-size: 0.7rem;
  line-height: 1.4;
}

.optimize-confirm-note {
  margin-top: 0.8rem;
  padding: 0.7rem;
  border: 1px solid var(--border);
  border-radius: 0.55rem;
  background: var(--bg-secondary);
  color: var(--text-secondary);
  font-size: 0.76rem;
  line-height: 1.45;
}

.modal-actions {
  margin-top: 1rem;
}

@media (max-width: 768px) {
  .optimize-confirm-impact,
  .optimize-apply-mode {
    grid-template-columns: 1fr;
  }
}
</style>
