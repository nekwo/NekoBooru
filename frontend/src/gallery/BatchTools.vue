<template>
  <BatchPanel
    v-if="selectMode"
    :dock="batchDock"
    :panel-style="batchPanelStyle"
    :selected-count="counts.total"
    :changeable-count="changeableIds.length"
    :left-out-count="leftOutCount"
    :breakdown="booru.remoteActive || counts.remote ? counts : null"
    :busy="busy"
    :auto-job="batchAutoJob"
    :operation="batchOperation"
    @resize-start="startBatchResize"
    @set-dock="setBatchDock"
    @select-page="selectAllVisible"
    @clear="clearSelection"
    @delete="edits.deleteSelected"
    @done="toggleSelectMode"
    @cancel-job="cancelBatchAutoTag"
  >
    <template v-if="counts.remote > 0 || importer.queue.items.length" #remote>
      <ImportCard :queue="importer.importQueue" :selected-remote="selectedRemotePosts" />
    </template>
    <AiTagCard v-if="mayDo('useAi')" :ai="ai" :selected-count="changeableIds.length" :busy="busy" />
    <PostInspectorCard
      :post="inspectedLibraryPost"
      :remote-post="inspectedRemotePost"
      :semantic-analysis="inspectedSemanticAnalysis"
      :semantic-loading="inspectedSemanticLoading"
      @picture-failed="renewLinks"
    />
    <BulkTagCard :edits="edits" :selected-count="changeableIds.length" :busy="busy" />
    <MediaOptimizeCard
      :optimizer="optimizer"
      :selected-count="changeableIds.length"
      :busy="busy"
      :compact="batchDock === 'right'"
    />
    <OrganizeCard
      :selected-count="changeableIds.length"
      :busy="busy"
      :can-move="uploadLibrary.canMoveThere"
      @move="edits.moveSelectedToServerLibrary"
      @add-to-pool="edits.openPoolModal"
      @delete="edits.deleteSelected"
    />
  </BatchPanel>

  <AddToPoolModal :edits="edits" :selected-count="changeableIds.length" :busy="busy" />

  <MediaOptimizeDialogs :optimizer="optimizer" :busy="busy" />
</template>

<script setup>
import { onMounted } from 'vue'
import { api } from '../api'
import { mayDo } from '../account'
import { useUploadLibraryStore } from '../posts'
import { ImportCard } from './booru'
import {
  AddToPoolModal,
  AiTagCard,
  BatchPanel,
  BulkTagCard,
  MediaOptimizeCard,
  MediaOptimizeDialogs,
  OrganizeCard,
  PostInspectorCard,
  useBatchAiTagging,
  useBatchDock,
  useBatchMediaOptimize,
  useBatchPostEdits,
} from './batch'
import { isElsewhere } from '../ui'
import { usePostSemanticAnalysis } from './usePostSemanticAnalysis.js'

// Everything you can do to the selected posts. Most visits never select one, so
// the home view downloads this the first time it is needed and keeps it from
// then on: a running job and the choices made survive leaving edit mode.
const props = defineProps({
  // What the home view's composables return: usePostBrowser(),
  // useHomeBooruSearch(), useMixedSelection(), useBatchOperations() and
  // useHomeImport().
  browser: { type: Object, required: true },
  booru: { type: Object, required: true },
  selection: { type: Object, required: true },
  operations: { type: Object, required: true },
  importer: { type: Object, required: true },
})

const {
  selectMode,
  changeableIds,
  leftOutCount,
  selectedRemotePosts,
  counts,
  inspectedLibraryPost,
  inspectedRemotePost,
  librarySelection,
  toggleSelectMode,
  selectAllVisible,
  clearSelection,
} = props.selection
const { busy, batchAutoJob, batchOperation, cancelBatchAutoTag } = props.operations

const uploadLibrary = useUploadLibraryStore()
const { batchDock, batchPanelStyle, setBatchDock, startBatchResize } = useBatchDock()

const ai = useBatchAiTagging({ selection: librarySelection, operations: props.operations })
// Edits patch imported posts too (booru.updateLibraryPost), not only the page.
const edits = useBatchPostEdits({
  selection: librarySelection,
  operations: props.operations,
  browser: { ...props.browser, updateLocalPost: props.booru.updateLibraryPost },
})
const optimizer = useBatchMediaOptimize({ selection: librarySelection, operations: props.operations, browser: props.browser })
const { inspectedSemanticAnalysis, inspectedSemanticLoading } = usePostSemanticAnalysis(inspectedLibraryPost)

// Links to an image CDN run out while the page is open; each dead one is asked
// about once. The post can be one imported here that no page of the grid shows.
let renewed = ''
async function renewLinks(post) {
  if (!post || !isElsewhere(post.thumbUrl) || post.thumbUrl === renewed) return
  renewed = post.thumbUrl
  const fresh = await api.getPost(post.id).catch(() => null)
  if (fresh) props.booru.updateLibraryPost(post.id, { thumbUrl: fresh.thumbUrl, contentUrl: fresh.contentUrl })
}

onMounted(ai.loadBatchAiSettings)
</script>
