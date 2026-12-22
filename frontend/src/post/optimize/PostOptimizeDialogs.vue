<template>
  <MediaOptimizePreview
    v-if="optimizePreviewOpen && optimizePreview?.previewUrl"
    :item="optimizePreview"
    :alt="`Optimized preview of ${post.filename}`"
    :title="optimizePreviewIsSocial ? 'Social-compatible MP4 preview' : optimizePreviewCanApply ? 'Temporary optimized preview' : 'Current file preview'"
    :detail="`${optimizePreviewAssessment} · ${optimizePreviewDimensionSummary}`"
    @close="optimizePreviewOpen = false"
  />

  <MediaOptimizeConfirm
    v-if="showOptimizeConfirm"
    v-model:apply-mode="postOptimizeApplyMode"
    intro="The exact preview you reviewed will be used."
    :modes="modes"
    :savings="optimizePreviewSavings"
    :social="optimizePreviewIsSocial"
    :busy="optimizeBusy"
    @close="showOptimizeConfirm = false"
    @confirm="confirmOptimizeCurrentPost"
  />
</template>

<script setup>
import { computed } from 'vue'
import { MediaOptimizeConfirm, MediaOptimizePreview } from '../../media'

const props = defineProps({
  post: {
    type: Object,
    required: true,
  },
  // The object returned by usePostPageOptimize().
  optimize: {
    type: Object,
    required: true,
  },
})

const {
  optimizePreview,
  optimizePreviewOpen,
  optimizePreviewIsSocial,
  optimizePreviewCanApply,
  optimizePreviewAssessment,
  optimizePreviewDimensionSummary,
  optimizePreviewSavings,
  showOptimizeConfirm,
  postOptimizeApplyMode,
  optimizeBusy,
  confirmOptimizeCurrentPost,
} = props.optimize

const modes = computed(() => ({
  replace: {
    title: 'Replace the stored original?',
    label: 'Replace this post',
    description: 'Updates the existing media while retaining this post’s metadata and relationships.',
    note: 'NekoBooru revalidates the reviewed bytes, content hash, and source version before replacing the original.',
    action: 'Replace Original',
  },
  create: {
    title: 'Create a new post?',
    label: 'Create new post',
    description: `Keeps this post untouched and copies its ${props.post.tags.length} tag${props.post.tags.length === 1 ? '' : 's'}, safety, and source.`,
    note: 'NekoBooru creates a separate post after revalidating the reviewed bytes. The current post remains unchanged.',
    action: 'Create New Post',
  },
}))
</script>
