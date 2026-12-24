<template>
  <div
    v-if="allowed"
    v-show="!search || search.isShown(id)"
    class="setting"
    :class="`setting-${kind}`"
    :data-setting="id"
    :role="kind === 'group' ? 'group' : undefined"
    :aria-labelledby="kind === 'group' ? `${controlId}-title` : undefined"
  >
    <div v-if="kind === 'toggle'" class="setting-check">
      <slot :control="control" />
    </div>
    <div class="setting-text">
      <component
        :is="kind === 'group' ? 'h4' : 'label'"
        :id="`${controlId}-title`"
        class="setting-title"
        :for="kind === 'group' ? undefined : controlId"
      ><SettingsMark :text="setting.title" :terms="terms" /></component>
      <p :id="`${controlId}-text`" class="setting-description">
        <SettingsMark :text="setting.description" :terms="terms" />
      </p>
      <details v-if="setting.more" class="setting-more" :open="foundInMore">
        <summary>More detail</summary>
        <p><SettingsMark :text="setting.more" :terms="terms" /></p>
      </details>
      <p v-if="waiting.length" class="setting-found">Turn this on to see: {{ waiting.join(', ') }}.</p>
      <p v-else-if="foundBySynonym" class="setting-found">Related to “{{ search.query.value.trim() }}”.</p>
    </div>
    <div v-if="kind !== 'toggle'" class="setting-control">
      <slot :control="control" />
    </div>
    <div v-if="$slots.after || status?.show" class="setting-after">
      <slot name="after" />
      <SettingsStatus :status="status" />
    </div>
  </div>
</template>

<script setup>
import { computed, inject } from 'vue'
import SettingsMark from './SettingsMark.vue'
import SettingsStatus from './SettingsStatus.vue'
import { findSetting, isOffered } from './settingsIndex.js'
import { settingsSearchKey, textMatches } from './useSettingsSearch.js'
import { useAuthStore } from '../../account'

const props = defineProps({
  // A row in settingsIndex.js, which holds the title and the texts.
  id: { type: String, required: true },
  // toggle: a checkbox. field: one input beside its text.
  // group: several controls, or something to read, below its text.
  kind: { type: String, default: 'toggle' },
  // Feedback for this one setting: { show, success, message }.
  status: { type: Object, default: null },
})

const authStore = useAuthStore()
const setting = findSetting(props.id)
const controlId = `setting-${props.id}`
const control = { id: controlId, 'aria-describedby': `${controlId}-text` }
const allowed = computed(() => isOffered(setting, authStore))

const search = inject(settingsSearchKey, null)
const terms = computed(() => search?.terms.value || [])
const waiting = computed(() => search?.results.value.waiting[props.id] || [])
const isMatch = computed(() => terms.value.length > 0 && search.isShown(props.id))
const foundOnTop = computed(() => textMatches(`${setting.title} ${setting.description}`, terms.value))
const foundInMore = computed(() => isMatch.value && !foundOnTop.value
  && textMatches(`${setting.title} ${setting.description} ${setting.more || ''}`, terms.value))
const foundBySynonym = computed(() => isMatch.value && !foundOnTop.value && !foundInMore.value)
</script>

<style scoped>
.setting {
  display: grid;
  gap: 0.35rem 0.85rem;
  padding: 1rem 0;
  border-top: 1px solid var(--border);
}

/* Opened from the list of all settings. */
.setting:focus {
  outline: 2px solid var(--accent);
  outline-offset: 0.5rem;
  border-radius: 0.25rem;
}

.setting:last-child {
  padding-bottom: 0;
}

.setting-toggle {
  grid-template-columns: 1.15rem minmax(0, 1fr);
}

.setting-field {
  grid-template-columns: minmax(0, 1fr) minmax(0, 17rem);
  align-items: start;
}

.setting-group {
  grid-template-columns: minmax(0, 1fr);
}

.setting-title {
  display: block;
  color: var(--text-primary);
  font-size: 0.95rem;
  font-weight: 600;
  line-height: 1.4;
}

.setting-toggle .setting-title {
  cursor: pointer;
}

.setting-description,
.setting-more {
  max-width: 68ch;
  color: var(--text-secondary);
  font-size: 0.88rem;
  line-height: 1.5;
}

.setting-more summary {
  width: fit-content;
  color: var(--settings-link);
  cursor: pointer;
}

.setting-found {
  color: var(--text-secondary);
  font-size: 0.85rem;
  font-style: italic;
}

.setting-group .setting-control {
  margin-top: 0.4rem;
}

.setting-after {
  display: grid;
  gap: 0.5rem;
}

.setting-toggle .setting-after {
  grid-column: 2;
}

.setting-field .setting-after {
  grid-column: 1 / -1;
}

@media (max-width: 600px) {
  .setting-field {
    grid-template-columns: minmax(0, 1fr);
  }
}
</style>
