<template>
  <PostPageFrame
    v-if="post"
    ref="mediaViewer"
    :src="post.contentUrl"
    :read-src="ownFileUrl(post)"
    :alt="post.filename"
    :type="mediaType"
    :thumb="post.thumbUrl"
    :width="post.width || 0"
    :height="post.height || 0"
    :wide-frame="wideFrame"
    :sidebar-hidden="sidebarHidden"
    :zoom-animation="zoomAnimation"
    :has-prev="prevId != null"
    :has-next="nextId != null"
    @close="handleClose"
    @failed="askForLinks"
    @prev="goToPrev"
    @next="goToNext"
    @toggle-zoom-animation="toggleZoomAnimation"
    @toggle-wide-frame="toggleWideFrame"
    @toggle-sidebar-hidden="toggleSidebarHidden"
  >
    <template #sidebar>
      <PostInfoSection :post="post" :readonly-rating="!editable" @set-safety="setSafety" />

      <PostSemanticDescription :analysis="analysis" :editable="editable" />

      <div class="sidebar-section">
        <h3>Tags</h3>
        <TaggingNote :post-id="post.id" />
        <div :class="{ 'tag-scroll-box': tagListScrolls }">
          <TagSidebar :tags="post.tagDetails || post.tags" :library="postsStore.library" />
        </div>
        <button v-if="editable" class="btn btn-secondary edit-tags-btn" @click="editTags">
          Edit Tags
        </button>
      </div>

      <div class="sidebar-section actions">
        <button
          class="btn"
          :class="{ 'btn-danger': post.isFavorited }"
          @click="toggleFavorite"
        >
          {{ post.isFavorited ? '&#x1F494; Unfavorite' : '&#x1F43E; Favorite' }}
        </button>
        <template v-if="editable">
          <button class="btn btn-secondary" @click="openPoolModal">
            Add to Pool
          </button>
          <button v-if="canMove" class="btn btn-secondary" :disabled="moving" @click="movePost">
            {{ moving ? 'Moving...' : 'Move to server library' }}
          </button>
          <button class="btn btn-danger" @click="deletePost">
            Delete
          </button>
        </template>
        <button v-if="canReport && !justReported" class="btn btn-secondary" @click="openReport">Report</button>
        <p v-if="canReport && justReported" class="post-action-note" role="status">Reported. An admin will look at it.</p>
        <p v-if="moveResult" class="post-action-note" :role="moveResult.success ? 'status' : 'alert'">{{ moveResult.text }}</p>
      </div>

      <!-- Per-post tools, one tab each, below the post actions. -->
      <PostToolsSection
        :post="post"
        :media-type="mediaType"
        :editable="editable"
        :layout="layout"
        :auto-tag="autoTag"
        :search="search"
        :optimize="optimize"
      />

      <CommentSection :post-id="post.id" :waiting="waiting" :editable="editable" />
    </template>

    <template #default>
      <PostOptimizeDialogs :post="post" :optimize="optimize" />

      <!-- Tag Editor Modal -->
      <PostTagEditorModal :editor="tagEditor" />

      <PostReportModal :report="report" />

      <!-- Pool Modal -->
      <div v-if="showPoolModal" class="modal-overlay" @click.self="showPoolModal = false">
        <div class="modal">
          <h2>Add to Pool</h2>
          <p v-if="poolsState === 'failed'" role="alert">The pools could not be loaded.</p>
          <p v-else-if="poolsState === 'ready' && !pools.length">There is no pool this post can go in yet.</p>
          <select v-else v-model="selectedPool" class="pool-select" aria-label="Pool">
            <option value="">{{ poolsState === 'loading' ? 'Loading pools...' : 'Select a pool...' }}</option>
            <option v-for="pool in pools" :key="pool.id" :value="pool.id">
              {{ pool.name }}
            </option>
          </select>
          <div class="modal-actions">
            <button class="btn btn-secondary" @click="showPoolModal = false">Cancel</button>
            <button class="btn" @click="addToPool" :disabled="!selectedPool">Add</button>
          </div>
        </div>
      </div>

      <PostAutoTagModals :auto-tag="autoTag" />
    </template>
  </PostPageFrame>
  <div v-else-if="loading" class="post-state post-loading">Loading...</div>
  <div v-else class="post-state">Post not found</div>
</template>

<script setup>
import { ref, computed, onMounted, onUnmounted, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import api from '../api'
import { loadAllPools } from '../pools'
import { mayEdit, postUrl, sameLibrary, takeEarlyAnswer, TaggingNote, usePostsStore, useTaggingStore } from '../posts'
import { TagSidebar } from '../tags'
import { ownFileUrl, useFreshLinks } from '../ui'
import CommentSection from './CommentSection.vue'
import PostPageFrame from './PostPageFrame.vue'
import PostInfoSection from './PostInfoSection.vue'
import {
  PostAutoTagModals,
  PostSemanticDescription,
  usePostPageAiAnalysis,
  usePostPageAutoTag,
} from './ai-tags'
import PostReportModal from './PostReportModal.vue'
import PostToolsSection from './PostToolsSection.vue'
import { PostOptimizeDialogs, usePostPageOptimize } from './optimize'
import PostTagEditorModal from './PostTagEditorModal.vue'
import { usePostMove } from './usePostMove.js'
import { usePostNeighbors } from './usePostNeighbors.js'
import { usePostPageLayout } from './usePostPageLayout.js'
import { usePostReport } from './usePostReport.js'
import { usePostPageSearch } from './usePostPageSearch.js'
import { usePostPageTagEditor } from './usePostPageTagEditor.js'

const route = useRoute()
const router = useRouter()
const postsStore = usePostsStore()

const post = ref(null)
// Of a post somebody shares, only what works is offered: looking, favouriting, searching.
const editable = computed(() => mayEdit(post.value))
const { prevId, nextId, showNeighbors, stayAtNeighbors, leaveNeighbors } = usePostNeighbors()
const loading = ref(true)
// The server has not been asked about the post on the page yet.
const waiting = ref(true)
// Short tag lists stay inline; only longer ones get their own scroll box.
const TAG_SCROLL_THRESHOLD = 12
const tagListScrolls = computed(() => (post.value?.tagDetails || post.value?.tags || []).length > TAG_SCROLL_THRESHOLD)
const showPoolModal = ref(false)
const pools = ref([])
const poolsState = ref('loading') // 'loading', 'ready' or 'failed'
const selectedPool = ref('')
const mediaViewer = ref(null)

const mediaType = computed(() => {
  if (!post.value) return 'image'
  const ext = post.value.extension
  if (['.webm', '.mp4'].includes(ext)) return 'video'
  if (ext === '.gif') return 'gif'
  return 'image'
})
const analysis = usePostPageAiAnalysis({ post })
const { showPostAiAnalysis, loadPostAiAnalysis } = analysis

const tagEditor = usePostPageTagEditor({ post, loadPost })
const { showTagEditor, editedTags, openTagEditor } = tagEditor

const autoTag = usePostPageAutoTag({ post, mediaType, mediaViewer, editedTags, loadPostAiAnalysis })
const {
  showAutoTagModal,
  showAutoProcessModal,
  stopAutoLoadPolling,
  stopAutoTagTimer,
} = autoTag

const { canMove, moving, moveResult, movePost } = usePostMove({ post, loadPost })

const report = usePostReport({ post })
const { reporting, canReport, justReported, openReport } = report

const search = usePostPageSearch({ post, route, mediaType, mediaViewer })
const { resetSearch, refreshExtensionAvailable } = search

const optimize = usePostPageOptimize({ post, router, loadPost })
const { controls: optimizeControls, resetOptimize, stopOptimizePolling } = optimize

const layout = usePostPageLayout({ editable, autoTag, search, optimize })
const {
  wideFrame,
  sidebarHidden,
  zoomAnimation,
  toggleWideFrame,
  toggleZoomAnimation,
  toggleSidebarHidden,
} = layout

onMounted(() => {
  // The grid may have been scrolled far down.
  window.scrollTo?.(0, 0)
  showPost()
  window.addEventListener('keydown', onKeydown)
  refreshExtensionAvailable()
})

onUnmounted(() => {
  stopAutoLoadPolling()
  stopAutoTagTimer()
  stopOptimizePolling()
  clearTimeout(restTimer)
  leaveNeighbors()
  window.removeEventListener('keydown', onKeydown)
})

// Whatever changes the post here, the grid behind this page shows it too.
watch(post, (shown) => { if (shown) postsStore.rememberPost(shown) }, { flush: 'sync' })

const ownRouteName = route.name
watch(() => route.params.id, () => {
  if (route.name === ownRouteName) showPost()
})

// Holding an arrow key passes posts faster than the server answers. A known post
// that follows the previous one this soon is shown as it is known; the server is
// only asked about the one the page rests on.
const PASSING_MS = 300
const REST_MS = 200
let shownAt = -Infinity
let restTimer = null

// Raised by every post shown, every load and every edit here: an answer asked for
// earlier is about another post, or from before the edit, and is not used.
let latest = 0
let loadInterrupted = false

// The post at this address: at once if the grid or a preload knows it, and in
// any case as the server has it now.
function showPost() {
  const id = route.params.id
  clearTimeout(restTimer)
  latest += 1
  loadInterrupted = false
  loading.value = true
  waiting.value = true
  showTagEditor.value = false
  showPoolModal.value = false
  resetSearch()
  resetOptimize()
  post.value = postsStore.knownPost(id)
  if (post.value) optimizeControls.refreshProfile()
  showPostAiAnalysis(id)
  showNeighbors(id)
  const passing = post.value && performance.now() - shownAt < PASSING_MS
  shownAt = performance.now()
  if (passing) restTimer = setTimeout(loadPost, REST_MS)
  else loadPost()
}

// Replace, not push: stepping through posts must not stack history entries,
// so Close (router.back) lands on the page the post was opened from.
function goToPrev() {
  if (prevId.value != null) router.replace(`/post/${prevId.value}`)
}

function goToNext() {
  if (nextId.value != null) router.replace(`/post/${nextId.value}`)
}

function onKeydown(e) {
  // Don't hijack arrows while typing or when a modal/overlay is open.
  if (showTagEditor.value || showPoolModal.value || reporting.value || showAutoTagModal.value || showAutoProcessModal.value) return
  const el = e.target
  const tag = el?.tagName?.toLowerCase()
  if (tag === 'input' || tag === 'textarea' || tag === 'select' || el?.isContentEditable) return
  if (e.metaKey || e.ctrlKey || e.altKey) return
  if (e.key === 'ArrowLeft') {
    if (prevId.value != null) { e.preventDefault(); goToPrev() }
  } else if (e.key === 'ArrowRight') {
    if (nextId.value != null) { e.preventDefault(); goToNext() }
  }
}

async function loadPost() {
  const id = route.params.id
  askAboutSurroundings()
  const asked = ++latest
  loadInterrupted = false
  loading.value = true
  try {
    const answer = await takeEarlyAnswer(postUrl(id)) || await api.getPost(id)
    if (asked !== latest) return
    const sameFile = Boolean(post.value) && ownFileUrl(post.value) === ownFileUrl(answer)
    post.value = answer
    if (!sameFile) optimizeControls.refreshProfile()
  } catch (e) {
    if (asked !== latest) return
    if (e?.status === 404) postsStore.forgetPost(id)
    // Not reachable just now: what is already on the page stays.
    if (e?.status === 404 || !post.value) post.value = null
  } finally {
    if (asked === latest) loading.value = false
  }
}

const askForLinks = useFreshLinks(loadPost)

// What is shown around a post, once for each post the page rests on. The comments
// follow `waiting`.
function askAboutSurroundings() {
  clearTimeout(restTimer)
  if (!waiting.value) return
  waiting.value = false
  loadPostAiAnalysis()
  stayAtNeighbors()
  if (editable.value) tagging.lookAt([Number(route.params.id)])
}

// The AI tagged this post after it was saved.
const tagging = useTaggingStore()
watch(() => tagging.tagged, (tagged) => {
  if (!tagged || tagged.id !== post.value?.id) return
  applyEdit(post.value, tagged)
  loadPostAiAnalysis()
  resumeLoading()
}, { flush: 'sync' })

// `target` was changed on the server; by now another post may be on the page.
function applyEdit(target, changes) {
  if (post.value?.id !== target.id) {
    postsStore.rememberPost({ ...(postsStore.knownPost(target.id) || target), ...changes })
    return
  }
  clearTimeout(restTimer) // resumeLoading() asks instead, once the edit is saved.
  latest += 1
  loadInterrupted = loading.value
  post.value = { ...post.value, ...changes }
}

// An edit made while the post was still loading set that answer aside.
function resumeLoading() {
  if (loadInterrupted) loadPost()
}

// The dialog starts from the post's current tags, so not from the grid's older copy.
async function editTags() {
  const id = route.params.id
  if (loading.value) await untilLoaded()
  if (post.value && id === route.params.id) openTagEditor()
}

function untilLoaded() {
  return new Promise((resolve) => {
    const stop = watch(loading, (busy) => {
      if (busy) return
      stop()
      resolve()
    })
  })
}

function openPoolModal() {
  showPoolModal.value = true
  selectedPool.value = ''
  loadPools(post.value)
}

async function loadPools(target) {
  poolsState.value = 'loading'
  pools.value = []
  try {
    const found = await loadAllPools(api)
    if (post.value?.id !== target.id) return
    pools.value = found.filter((pool) => sameLibrary(pool, target))
    poolsState.value = 'ready'
  } catch (e) {
    console.error('Failed to load pools:', e)
    if (post.value?.id === target.id) poolsState.value = 'failed'
  }
}

async function toggleFavorite() {
  const target = post.value
  try {
    const result = await api.toggleFavorite(target.id)
    applyEdit(target, { isFavorited: result.isFavorited })
  } catch (e) {
    alert('Failed to toggle favorite: ' + e.message)
  }
  resumeLoading()
}

async function setSafety(safety) {
  const target = post.value
  if (target.safety === safety) return
  applyEdit(target, { safety })
  try {
    await api.updatePost(target.id, { safety })
  } catch (e) {
    alert('Failed to update safety: ' + e.message)
    applyEdit(target, { safety: target.safety })
  }
  resumeLoading()
}

async function addToPool() {
  if (!selectedPool.value) return
  try {
    await api.addPostsToPool(selectedPool.value, [post.value.id])
    showPoolModal.value = false
    selectedPool.value = ''
    alert('Added to pool')
  } catch (e) {
    alert('Failed to add to pool: ' + e.message)
  }
}

async function deletePost() {
  if (!confirm('Are you sure you want to delete this post?')) return
  const { id } = post.value
  try {
    await api.deletePost(id)
    postsStore.forgetPost(id)
    if (post.value?.id === id) router.back()
  } catch (e) {
    alert('Failed to delete post: ' + e.message)
  }
}

function handleClose() {
  router.back()
}
</script>

<style scoped>
.edit-tags-btn {
  margin-top: 0.75rem;
  width: 100%;
}

.post-action-note {
  flex-basis: 100%;
  color: var(--text-secondary);
  font-size: 0.85rem;
}

.pool-select {
  width: 100%;
}

@media (max-width: 480px) {
  .edit-tags-btn {
    font-size: 0.85rem;
  }
}
</style>
<style scoped src="./postSidebar.css"></style>
<style scoped src="../ui/modal.css"></style>
