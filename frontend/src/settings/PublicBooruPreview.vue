<template>
  <p v-if="missing" class="settings-note">{{ missing }}</p>
  <p v-else-if="!preview || preview.state === 'loading'" class="settings-note" role="status">Looking for the posts...</p>
  <div v-else-if="preview.state === 'failed'" class="settings-inline">
    <p class="settings-note" role="alert">The preview could not be made: {{ preview.message }}</p>
    <button type="button" class="btn btn-secondary btn-sm" @click="$emit('turn', preview.page)">Try again</button>
  </div>
  <div v-else class="preview">
    <p class="preview-count" role="status">
      <strong>{{ count }}</strong>
      <template v-if="!preview.total">. They appear here once a post fits.</template>
    </p>
    <PublishedPost v-if="shown" :post="shown">
      <button type="button" class="btn btn-secondary" @click="shown = null">Back to the preview</button>
    </PublishedPost>
    <template v-else-if="preview.total">
      <PublishedGrid :posts="preview.posts" @open="shown = $event" />
      <Pagination v-if="preview.pages > 1" :model-value="preview.page" :pages="preview.pages" @update:model-value="$emit('turn', $event)" />
    </template>
  </div>
</template>

<script setup>
import { computed, ref, watch } from 'vue'
import { PublishedGrid, PublishedPost } from '../posts'
import { Pagination } from '../ui'

const props = defineProps({
  // From useSettingsPublicBooru().
  preview: { type: Object, default: null },
  // What has to be chosen before there is anything to show.
  missing: { type: String, default: '' },
})
defineEmits(['turn'])

const shown = ref(null)
watch(() => props.preview, () => { shown.value = null })

const count = computed(() => {
  const total = props.preview.total || 0
  if (!total) return 'No posts'
  return `${total.toLocaleString()} post${total === 1 ? '' : 's'}`
})
</script>

<style scoped>
.preview {
  --wall-row: 110px;
  display: grid;
  grid-template-columns: minmax(0, 1fr);
  gap: 0.75rem;
}

.preview-count {
  color: var(--text-primary);
}
</style>
