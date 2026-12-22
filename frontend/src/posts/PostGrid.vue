<template>
  <div class="post-grid" :class="{ 'is-loading': loading && posts.length > 0 }">
    <PostCard
      v-for="(post, index) in visiblePosts"
      :key="post.id"
      :post="post"
      :select-mode="selectMode"
      :selected="selectedSet.has(post.id)"
      :first="index < FIRST_ON_SCREEN"
      @toggle="$emit('toggle', $event)"
      @hold-select="$emit('hold-select', $event)"
      @hover-post="$emit('hover-post', $event)"
      @picture-failed="onPictureFailed"
    />
    <div
      v-if="visiblePosts.length < posts.length"
      ref="renderSentinel"
      class="rendering-state"
    >
      <span>Showing {{ visiblePosts.length }} of {{ posts.length }} posts</span>
      <button class="btn btn-secondary" type="button" @click="showMorePosts">
        Show more
      </button>
    </div>
    <div v-if="error && !loading" class="error-state" role="alert">
      <div class="neko-face">(=&#xD7;&#xFE4F;&#xD7;=)</div>
      <div>{{ error }}</div>
      <button class="btn btn-secondary" type="button" @click="$emit('retry')">Try again</button>
    </div>
    <div v-else-if="posts.length === 0 && !loading" class="empty-state">
      <div class="neko-face">(=^&#xB7;&#x2D8;&#xB7;^=)</div>
      <div>No posts found, nyaa~</div>
    </div>
    <div v-if="loading && posts.length === 0" class="loading-state">
      <div class="neko-loading">
        <span>&#x1F43E;</span><span>&#x1F43E;</span><span>&#x1F43E;</span>
      </div>
      <div>Fetching posts...</div>
    </div>
  </div>
</template>

<script setup>
import { computed, nextTick, onBeforeUnmount, ref, watch } from 'vue'
import { isElsewhere } from '../ui'
import PostCard from './PostCard.vue'

const props = defineProps({
  posts: {
    type: Array,
    required: true,
  },
  loading: {
    type: Boolean,
    default: false,
  },
  // Why the posts could not be loaded, for the user to read.
  error: {
    type: String,
    default: '',
  },
  selectMode: {
    type: Boolean,
    default: false,
  },
  selectedIds: {
    type: Array,
    default: () => [],
  },
})

const emit = defineEmits(['toggle', 'hold-select', 'hover-post', 'retry'])

// About the first screen of cards: their pictures are asked for first.
const FIRST_ON_SCREEN = 12
const INITIAL_RENDER_LIMIT = 100
const RENDER_BATCH_SIZE = 100

const visibleCount = ref(INITIAL_RENDER_LIMIT)
const renderSentinel = ref(null)
let observer = null

const selectedSet = computed(() => new Set(props.selectedIds))
const visiblePosts = computed(() => props.posts.slice(0, visibleCount.value))

watch(
  () => props.posts,
  async () => {
    visibleCount.value = INITIAL_RENDER_LIMIT
    await nextTick()
    observeSentinel()
  },
  { immediate: true }
)

watch(visibleCount, async () => {
  await nextTick()
  observeSentinel()
})

onBeforeUnmount(disconnectObserver)

// Links to an image CDN run out. A page that was open for longer asks for its
// posts again, which bring new ones; not over and over, should the CDN be down.
const ASK_AGAIN_AFTER_MS = 5 * 60_000
let askedAgain = -Infinity

function onPictureFailed(post) {
  if (!isElsewhere(post.thumbUrl) || performance.now() - askedAgain < ASK_AGAIN_AFTER_MS) return
  askedAgain = performance.now()
  emit('retry')
}

function showMorePosts() {
  visibleCount.value += RENDER_BATCH_SIZE
}

function observeSentinel() {
  disconnectObserver()
  if (!renderSentinel.value || visibleCount.value >= props.posts.length) return
  if (!('IntersectionObserver' in window)) return

  observer = new IntersectionObserver((entries) => {
    if (entries.some((entry) => entry.isIntersecting)) {
      showMorePosts()
    }
  }, {
    rootMargin: '600px 0px',
  })
  observer.observe(renderSentinel.value)
}

function disconnectObserver() {
  if (observer) {
    observer.disconnect()
    observer = null
  }
}
</script>

<style scoped>
.post-grid {
  display: grid;
  /* Fixed widths, not 1fr: stretched columns would swallow small zoom steps. */
  grid-template-columns: repeat(auto-fill, min(100%, calc(180px * var(--thumb-scale, 1))));
  justify-content: space-evenly;
  gap: 0.75rem;
  transition: opacity 0.15s;
}

.post-grid.is-loading {
  opacity: 0.6;
  pointer-events: none;
}

.empty-state,
.error-state,
.loading-state,
.rendering-state {
  grid-column: 1 / -1;
  text-align: center;
  padding: 3rem;
  color: var(--text-secondary);
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 0.75rem;
}

.rendering-state {
  padding: 1rem;
  color: var(--text-muted);
  font-size: 0.9rem;
}

.neko-face {
  font-size: 2rem;
  color: var(--text-muted);
  user-select: none;
}

.neko-loading {
  display: inline-flex;
  gap: 0.3rem;
  font-size: 1.4rem;
}

.neko-loading span {
  animation: nekoBounce 0.6s ease-in-out infinite;
}

.neko-loading span:nth-child(2) {
  animation-delay: 0.15s;
}

.neko-loading span:nth-child(3) {
  animation-delay: 0.3s;
}

@keyframes nekoBounce {
  0%, 100% { transform: translateY(0); }
  50% { transform: translateY(-6px); }
}

@media (max-width: 768px) {
  .post-grid {
    grid-template-columns: repeat(auto-fill, min(100%, calc(140px * var(--thumb-scale, 1))));
    gap: 0.5rem;
  }

  .empty-state,
  .error-state,
  .loading-state {
    padding: 2rem;
  }
}

@media (max-width: 480px) {
  .post-grid {
    grid-template-columns: repeat(var(--thumb-phone-columns, 3), 1fr);
    gap: 0.35rem;
  }

  .empty-state,
  .error-state,
  .loading-state {
    padding: 1.5rem;
    font-size: 0.9rem;
  }
}

@media (max-width: 360px) {
  .post-grid {
    grid-template-columns: repeat(var(--thumb-phone-columns, 2), 1fr);
  }
}
</style>
