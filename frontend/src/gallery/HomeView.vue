<template>
  <div class="home-view" :style="gridStyle">
    <div class="toolbar">
      <div class="result-count">
        <span :class="{ 'loading-fade': loading }">{{ booru.resultCountLabel }}</span>
      </div>
      <div class="toolbar-controls">
        <div class="safety-filter">
          <label
            class="safety-checkbox safe"
            :class="{ active: safetyFilter.safe }"
            title="Safe"
          >
            <input type="checkbox" v-model="safetyFilter.safe" @change="onSafetyChange" />
          </label>
          <label
            class="safety-checkbox sketchy"
            :class="{ active: safetyFilter.sketchy }"
            title="Sketchy"
          >
            <input type="checkbox" v-model="safetyFilter.sketchy" @change="onSafetyChange" />
          </label>
          <label
            class="safety-checkbox unsafe"
            :class="{ active: safetyFilter.unsafe }"
            title="Unsafe"
          >
            <input type="checkbox" v-model="safetyFilter.unsafe" @change="onSafetyChange" />
          </label>
        </div>
        <button
          type="button"
          class="btn select-toggle"
          :class="selectMode ? 'btn-primary' : 'btn-secondary'"
          @click="toggleSelectMode"
          @pointerenter="loadBatchTools"
        >
          {{ selectMode ? 'Done' : 'Select' }}
        </button>
        <select v-if="libraryChoiceOffered && booru.libraryShown" v-model="libraryChoice" class="library-choice" aria-label="Whose posts to show">
          <option v-for="choice in libraryChoices" :key="choice.value" :value="choice.value">{{ choice.label }}</option>
        </select>
        <div class="sort-controls">
          <select v-model.number="perPageModel" @change="onPerPageChange" aria-label="Posts per page">
            <option v-for="option in perPageChoices" :key="option" :value="option">
              {{ option === PER_PAGE_DEFAULT ? 'Default' : option }} per page
            </option>
          </select>
          <select v-model="sortBy" @change="fetchPosts">
            <option value="date">Date</option>
            <option value="id">ID</option>
            <option value="size">Size</option>
          </select>
          <select v-model="sortOrder" @change="fetchPosts">
            <option value="desc">Newest first</option>
            <option value="asc">Oldest first</option>
          </select>
        </div>
        <ThumbZoom
          :percent="percent"
          :can-zoom-in="canZoomIn"
          :can-zoom-out="canZoomOut"
          @zoom-in="zoomIn"
          @zoom-out="zoomOut"
          @reset="resetZoom"
        />
      </div>
    </div>

    <BooruResults
      v-if="booru.remoteActive"
      :booru="booru"
      :library="{ posts, loading, error, page, pages, total }"
      :select-mode="selectMode"
      :selected-keys="selectedKeySet"
      :selected-library-ids="selectedLibraryIds"
      @page-change="onPageChange"
      @toggle="selection.toggle"
      @hold-select="selection.holdSelect"
      @hover-post="selection.hover"
      @library-toggle="onLibraryToggle"
      @library-hold="onLibraryHold"
      @library-hover="onLibraryHover"
      @library-retry="fetchPosts"
    />
    <template v-else>
      <Pagination
        v-model="page"
        :pages="pages"
        @update:modelValue="onPageChange"
      />

      <PostGrid
        :posts="posts"
        :loading="loading"
        :error="error"
        :select-mode="selectMode"
        :selected-ids="selectedLibraryIds"
        @toggle="onLibraryToggle"
        @hold-select="onLibraryHold"
        @hover-post="onLibraryHover"
        @retry="fetchPosts"
      />

      <Pagination
        v-model="page"
        :pages="pages"
        @update:modelValue="onPageChange"
      />
    </template>

    <BatchTools
      v-if="batchToolsWanted"
      :browser="browser"
      :booru="booru"
      :selection="selection"
      :operations="operations"
      :importer="importer"
    />

    <div v-if="actionMessage" class="action-toast" :class="actionMessageKind">
      {{ actionMessage }}
    </div>
  </div>
</template>

<script setup>
import { computed, defineAsyncComponent, nextTick, onActivated, onMounted, ref, toRef, watch } from 'vue'
import { useRoute } from 'vue-router'
import { PER_PAGE_DEFAULT, PostGrid, mayEdit, usePostsStore } from '../posts'
import { Pagination } from '../ui'
import ThumbZoom from './ThumbZoom.vue'
import { BooruResults, useHomeBooruSearch, useHomeImport } from './booru'
import { useBatchOperations } from './batch'
import { usePostBrowser } from './usePostBrowser.js'
import { useLibraryChoice } from './useLibraryChoice.js'
import { useMixedSelection } from './useMixedSelection.js'
import { useThumbZoom } from './useThumbZoom.js'
import { useAuthStore } from '../account'

// Most visits never select a post, so the batch tools are not in the first
// download: they come as the pointer reaches Select, or with the first hold.
const loadBatchTools = () => import('./BatchTools.vue')
const BatchTools = defineAsyncComponent(loadBatchTools)

const authStore = useAuthStore()
const { percent, canZoomIn, canZoomOut, zoomIn, zoomOut, resetZoom, gridStyle } = useThumbZoom()
// Booru search (docs/booru-search-plan.md section 4) only exists for users
// with canBrowseBoorus; without it this view renders exactly as it always has.
const browser = usePostBrowser({ offerDefaultPerPage: computed(() => authStore.canBrowseBoorus) })
const {
  sortBy,
  sortOrder,
  page,
  perPageModel,
  perPageChoices,
  safetyFilter,
  posts,
  total,
  pages,
  loading,
  error,
  fetchPosts,
  onSafetyChange,
  onPerPageChange,
  onPageChange,
} = browser

const { libraryChoice, libraryChoices, libraryChoiceOffered } = useLibraryChoice()
const booru = useHomeBooruSearch({ browser })

// --- Multi-select editing mode ---
// String keys across library and booru cards ('nekobooru:42', 'danbooru:7').
// The batch tools get `librarySelection`: library ids and posts only, plus
// posts imported from a booru while selected (booru.libraryPostById).
const postsStore = usePostsStore()
const selection = useMixedSelection(toRef(booru, 'entries'), {
  postByKey: booru.postByKey,
  libraryPostById: booru.libraryPostById,
  // A post selected on an earlier page is among those seen.
  mayChange: (id) => mayEdit(booru.libraryPostById(id) || postsStore.knownPost(id)),
})
const {
  selectMode,
  selectedKeySet,
  selectedLibraryIds,
  changeableIds,
  leftOutCount,
  toggleSelectMode,
  onLibraryToggle,
  onLibraryHold,
  onLibraryHover,
} = selection

const operations = useBatchOperations({
  selectedCount: () => changeableIds.value.length,
  leftOutCount: () => leftOutCount.value,
  selectMode,
  fetchPosts,
})
const { actionMessage, actionMessageKind } = operations

const batchToolsWanted = ref(false)
watch(selectMode, (on) => { if (on) batchToolsWanted.value = true })

// Booru imports from the Import card, section 4.4.
const importer = useHomeImport({ booru, selection, operations })

// Kept alive behind a post opened from here (KeptRouterView): come back to the
// same scroll position. It is noted as the address changes, because the page is
// already shorter once this view has left it.
const route = useRoute()
const ownRouteName = route.name
let keptScrollTop = 0
let libraryPostSeen = false
watch(() => route.name, (name, previous) => {
  if (previous === ownRouteName) keptScrollTop = window.scrollY
  if (name === 'post') libraryPostSeen = true
}, { flush: 'sync' })
onActivated(async () => {
  // Library posts are edited and deleted on their page; booru posts are not.
  if (libraryPostSeen) browser.refreshKeptPosts()
  libraryPostSeen = false
  if (!keptScrollTop) return
  await nextTick()
  window.scrollTo({ top: keptScrollTop, behavior: 'auto' })
})

onMounted(() => {
  browser.applyInitialRoute()
  booru.start()
  fetchPosts()
})
</script>

<style scoped>
.home-view {
  display: flex;
  flex-direction: column;
  gap: 1rem;
}

.toolbar {
  display: flex;
  justify-content: space-between;
  align-items: center;
  flex-wrap: wrap;
  gap: 0.5rem;
}

.result-count {
  color: var(--text-secondary);
  min-width: 120px;
}

.loading-fade {
  opacity: 0.5;
}

.toolbar-controls {
  display: flex;
  gap: 1rem;
  align-items: center;
}

.safety-filter {
  display: flex;
  align-items: center;
  gap: 0.35rem;
}

.safety-checkbox {
  width: 24px;
  height: 24px;
  border-radius: 4px;
  cursor: pointer;
  opacity: 0.3;
  transition: opacity 0.15s, transform 0.15s, box-shadow 0.15s;
  display: flex;
  align-items: center;
  justify-content: center;
}

.safety-checkbox:hover {
  transform: scale(1.1);
}

.safety-checkbox.active {
  opacity: 1;
  box-shadow: 0 2px 8px rgba(0, 0, 0, 0.2);
}

.safety-checkbox input {
  display: none;
}

.safety-checkbox.safe {
  background: #4ade80;
}

.safety-checkbox.sketchy {
  background: #facc15;
}

.safety-checkbox.unsafe {
  background: #f87171;
}

.sort-controls {
  display: flex;
  gap: 0.5rem;
}

.sort-controls select,
.library-choice {
  padding: 0.5rem;
}

.library-choice {
  max-width: 12rem;
  text-overflow: ellipsis;
}

.select-toggle {
  white-space: nowrap;
}

.action-toast {
  position: fixed;
  bottom: 1.5rem;
  left: 50%;
  transform: translateX(-50%);
  z-index: 60;
  padding: 0.75rem 1.25rem;
  border-radius: 0.5rem;
  color: white;
  box-shadow: 0 4px 16px var(--shadow);
  max-width: 90vw;
}

.action-toast.success {
  background: var(--success, #22c55e);
}

.action-toast.error {
  background: var(--coral, #f87171);
}

/* Mobile responsive styles */
@media (max-width: 768px) {
  .toolbar {
    gap: 0.75rem;
  }

  .toolbar-controls {
    width: 100%;
    flex-wrap: wrap;
    justify-content: space-between;
  }

  .result-count {
    font-size: 0.875rem;
    min-width: auto;
  }

  .safety-checkbox {
    width: 32px;
    height: 32px;
    border-radius: 6px;
  }

  .sort-controls select,
  .library-choice {
    padding: 0.4rem;
    font-size: 0.85rem;
  }
}

@media (max-width: 480px) {
  .home-view {
    gap: 0.75rem;
  }

  .toolbar {
    flex-direction: column;
    align-items: stretch;
    gap: 0.5rem;
  }

  .result-count {
    text-align: center;
    font-size: 0.8rem;
  }

  .toolbar-controls {
    flex-direction: column;
    gap: 0.5rem;
  }

  .safety-filter {
    justify-content: center;
    gap: 0.5rem;
  }

  .safety-checkbox {
    width: 36px;
    height: 36px;
  }

  .sort-controls,
  .library-choice {
    width: 100%;
    max-width: none;
  }

  .sort-controls select {
    flex: 1;
  }
}
</style>
