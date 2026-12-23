<template>
  <li ref="root">
    <div class="entry-head">
      <div class="entry-name">
        <h2>{{ name }}</h2>
        <p class="quiet">{{ shortAddress(booru.address) }}<template v-if="booru.private">, shared with you alone</template></p>
      </div>
      <div class="row">
        <router-link class="btn btn-secondary btn-sm" :to="searchOn(booru)">Search it</router-link>
        <button type="button" class="btn btn-secondary btn-sm" :disabled="busy || first" :aria-label="`Move ${name} up`" @click="$emit('move', -1)">Up</button>
        <button type="button" class="btn btn-secondary btn-sm" :disabled="busy || last" :aria-label="`Move ${name} down`" @click="$emit('move', 1)">Down</button>
        <button type="button" class="btn btn-secondary btn-sm" :disabled="busy" :aria-label="`Remove ${name}`" @click="$emit('remove')">Remove</button>
      </div>
    </div>
    <PictureStrip v-if="posts.length" :pictures="posts" @open="open" />
    <p v-else-if="state === 'loading'" class="quiet shelf-room" role="status">Loading its newest pictures...</p>
    <div v-else-if="state === 'failed'" class="row">
      <p class="problem" role="status">{{ problem }}</p>
      <button type="button" class="btn btn-secondary btn-sm" @click="load">Try again</button>
    </div>
    <p v-else class="quiet">{{ state === 'ready' ? 'It has no posts with the ratings you show.' : '' }}</p>
  </li>
</template>

<script setup>
import { computed, onBeforeUnmount, onMounted, ref } from 'vue'
import { useRouter } from 'vue-router'
import { api } from '../api'
import { loadAdapter, useBooruPostContextStore, useRemoteSourcesStore } from '../boorus'
import { loadSafetyFilter } from '../posts'
import PictureStrip from './PictureStrip.vue'
import { shortAddress } from './refusals.js'
import { searchOn } from './searchOn.js'

// One saved booru with its newest pictures, as far as the ticked ratings allow. A
// booru that does not answer says so here.
const props = defineProps({
  booru: { type: Object, required: true },
  first: { type: Boolean, required: true },
  last: { type: Boolean, required: true },
  busy: { type: Boolean, required: true },
})
defineEmits(['move', 'remove'])

const NEWEST = 20
const router = useRouter()
const context = useBooruPostContextStore()
const sources = useRemoteSourcesStore()

const name = computed(() => props.booru.title || props.booru.name)
const root = ref(null)
const posts = ref([])
const state = ref('') // '', 'loading', 'ready' or 'failed'
const problem = ref('')
const leaving = new AbortController()

async function load() {
  state.value = 'loading'
  const everywhere = loadSafetyFilter()
  const here = sources.siteRatings(props.booru.source)
  const safety = Object.fromEntries(Object.keys(here).map((level) => [level, here[level] && everywhere[level] !== false]))
  try {
    const adapter = await loadAdapter(props.booru.source)
    const found = await adapter.search({ options: { safety }, limit: NEWEST, api, signal: leaving.signal })
    posts.value = found.posts.filter((post) => safety[post.safety])
    state.value = 'ready'
  } catch (error) {
    if (leaving.signal.aborted) return
    problem.value = error.kind === 'network' || error.kind === 'upstream' ? 'It does not answer.'
      : error.kind === 'throttled' ? 'It has too much to do at the moment.' : error.message
    state.value = 'failed'
  }
}

function open(post) {
  context.open(posts.value)
  router.push({ name: 'booru-post', params: { site: post.site, id: post.id } })
}

// Every shelf is a question to somebody's server: asked when the shelf is looked at.
let observer = null
onMounted(() => {
  if (!('IntersectionObserver' in window)) return load()
  observer = new IntersectionObserver((seen) => {
    if (!seen.some((entry) => entry.isIntersecting)) return
    observer.disconnect()
    load()
  }, { rootMargin: '200px 0px' })
  observer.observe(root.value)
})
onBeforeUnmount(() => {
  observer?.disconnect()
  leaving.abort()
})
</script>

<style scoped src="./explore.css"></style>

<style scoped>
h2 {
  font-size: 1.5rem;
  line-height: 1.2;
}

/* As high as the pictures, so that nothing below jumps when they come. */
.shelf-room {
  min-height: clamp(96px, 14vw, 168px);
}
</style>
