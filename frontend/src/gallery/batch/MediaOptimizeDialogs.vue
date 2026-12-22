<template>
  <MediaOptimizeConfirm
    v-if="batchOptimizeConfirmOpen"
    v-model:apply-mode="batchOptimizeApplyMode"
    :intro="`The exact ${reviewed} preview file${reviewed === 1 ? '' : 's'} you reviewed will be used.`"
    :modes="MODES"
    :savings="batchOptimizePreviewSavings"
    :social="batchOptimizeIsSocial"
    :busy="busy"
    @close="batchOptimizeConfirmOpen = false"
    @confirm="confirmBatchMediaOptimize"
  />

  <MediaOptimizePreview
    v-if="batchOptimizePreviewItem?.previewUrl"
    :item="batchOptimizePreviewItem"
    :alt="`Optimized preview of post ${batchOptimizePreviewItem.postId}`"
    :title="`${batchOptimizePreviewItem.status === 'preview' ? 'Optimized preview' : 'Current file retained'} · Post #${batchOptimizePreviewItem.postId}`"
    :detail="`${formatFileSize(batchOptimizePreviewItem.oldSize)} → ${formatFileSize(batchOptimizePreviewItem.newSize)}`"
    @close="batchOptimizePreviewItem = null"
  />
</template>

<script setup>
import { computed } from 'vue'
import { MediaOptimizeConfirm, MediaOptimizePreview } from '../../media'
import { formatFileSize } from '../../ui'

const props = defineProps({
  // The object returned by useBatchMediaOptimize().
  optimizer: {
    type: Object,
    required: true,
  },
  busy: {
    type: Boolean,
    default: false,
  },
})

const {
  batchOptimizeConfirmOpen,
  batchOptimizeApplyMode,
  batchOptimizePreview,
  batchOptimizePreviewSavings,
  batchOptimizeIsSocial,
  batchOptimizePreviewItem,
  confirmBatchMediaOptimize,
} = props.optimizer

const reviewed = computed(() => batchOptimizePreview.value?.optimized || 0)

const MODES = {
  replace: {
    title: 'Apply reviewed media replacements?',
    label: 'Replace selected posts',
    description: 'Updates each original post with its exact reviewed preview.',
    note: 'Each reviewed artifact is revalidated against its source post and content hash before replacement.',
    action: 'Replace Reviewed Originals',
  },
  create: {
    title: 'Create new posts from reviewed media?',
    label: 'Create new posts',
    description: 'Keeps originals untouched and copies each post’s tags, safety, and source.',
    note: 'Each reviewed artifact becomes a separate post after its source version and content hash are revalidated.',
    action: 'Create New Posts',
  },
}
</script>
