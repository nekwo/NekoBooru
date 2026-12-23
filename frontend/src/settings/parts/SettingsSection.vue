<template>
  <CollapsibleSection
    v-if="allowed"
    :id="`section-${id}`"
    class="settings-part"
    v-show="search.isSectionShown(section)"
    :title="section.title"
    :open="search.searching.value || layout.isSectionOpen(id)"
    :fixed="search.searching.value"
    @toggle="layout.toggleSection(id)"
  >
    <template v-if="section.scope" #aside>
      <span class="section-scope" :class="{ indented: !search.searching.value }">{{ SCOPE_LABELS[section.scope] }}</span>
    </template>
    <p v-if="section.intro || section.saves" class="section-intro">
      {{ section.intro }}
      <span v-if="section.saves">{{ SAVES_LABELS[section.saves] }}</span>
    </p>
    <slot />
  </CollapsibleSection>
</template>

<script setup>
import { computed, inject } from 'vue'
import { CollapsibleSection } from '../../ui'
import { SAVES_LABELS, SCOPE_LABELS, findSection, isOffered } from './settingsIndex.js'
import { settingsLayoutKey } from './useSettingsLayout.js'
import { settingsSearchKey } from './useSettingsSearch.js'
import { useAuthStore } from '../../account'

const props = defineProps({
  // A section in settingsIndex.js.
  id: { type: String, required: true },
})

const authStore = useAuthStore()
const layout = inject(settingsLayoutKey)
const search = inject(settingsSearchKey)
const section = findSection(props.id)
// Not mounted at all where it is not offered, so it cannot load anything either.
const allowed = computed(() => isOffered(section, authStore))
</script>

<style scoped>
/* Below the header, for a link that leads here. */
.settings-part {
  scroll-margin-top: calc(60px + 1rem);
}

.section-scope {
  flex: none;
  padding: 0.15rem 0.6rem;
  border-radius: 1rem;
  background: var(--bg-tertiary);
  color: var(--text-secondary);
  font-size: 0.78rem;
  font-weight: 500;
}

@media (max-width: 600px) {
  .section-scope.indented {
    margin-left: 1.25rem;
  }
}

.section-intro {
  max-width: 72ch;
  padding-bottom: 1rem;
  color: var(--text-secondary);
  font-size: 0.9rem;
  line-height: 1.5;
}
</style>
