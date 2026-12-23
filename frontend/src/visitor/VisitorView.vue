<template>
  <div class="visitor">
    <section v-if="!booru && problem" class="visitor-alone" role="alert">
      <h1>{{ PROBLEMS[problem.kind].title }}</h1>
      <p>{{ PROBLEMS[problem.kind].text }}</p>
      <button v-if="problem.kind !== 'no-booru'" type="button" class="btn" :disabled="waiting > 0" @click="load">{{ againLabel }}</button>
    </section>

    <template v-else>
      <header v-if="booru" class="visitor-head" :class="{ small: postId }">
        <h1><router-link :to="searchFor('')">{{ title }}</router-link></h1>
        <template v-if="!postId">
          <p v-if="booru.description" class="visitor-description">{{ booru.description }}</p>
          <p class="visitor-facts">
            <span>{{ plural(booru.posts, 'post', 'posts') }}</span>
            <span v-if="booru.updatedAt">Last post added {{ day(booru.updatedAt) }}</span>
            <span v-if="booru.adult">Has adult pictures</span>
            <span v-if="contact.text">
              Contact:
              <a v-if="contact.url" :href="contact.url" rel="noopener noreferrer nofollow ugc">{{ contact.text }}</a>
              <template v-else>{{ contact.text }}</template>
            </span>
          </p>
          <AddToMine :address="address" />
        </template>
        <VisitorSearch ref="searchBox" :name="name" :query="query" @search="search" />
      </header>

      <div ref="results" class="visitor-results" :aria-busy="loading">
        <section v-if="problem" class="visitor-problem" role="alert">
          <h2>{{ PROBLEMS[problem.kind].title }}</h2>
          <p>{{ problem.message || PROBLEMS[problem.kind].text }}</p>
          <router-link v-if="problem.kind === 'no-post' || problem.kind === 'search'" class="btn" :to="searchFor('')">Show all posts</router-link>
          <button v-else type="button" class="btn" :disabled="waiting > 0" @click="load">{{ againLabel }}</button>
        </section>

        <PublishedPost v-else-if="post" :post="post" :search-for="(tag) => searchFor(booruSearchTag(tag.name, tag.displayName))">
          <nav class="visitor-steps" aria-label="Posts">
            <button ref="back" type="button" class="btn btn-secondary" @click="close">Back to {{ query ? 'the results' : 'all posts' }}</button>
            <template v-if="hasPrevious || hasNext">
              <button type="button" class="btn btn-secondary" :disabled="!hasPrevious" @click="step(-1)">Previous</button>
              <button type="button" class="btn btn-secondary" :disabled="!hasNext" @click="step(1)">Next</button>
            </template>
          </nav>
        </PublishedPost>

        <template v-else-if="found">
          <p v-if="query && found.total" class="visitor-count" role="status">{{ plural(found.total, 'post', 'posts') }} with “{{ query }}”</p>
          <PublishedGrid :posts="found.posts" :address-of="addressOf" @open="openPost" />
          <Pagination v-if="found.pages > 1" :model-value="page" :pages="found.pages" @update:model-value="turnTo" />
          <section v-if="!found.posts.length" class="visitor-problem" role="status">
            <template v-if="found.total">
              <h2>There is no page {{ page }}</h2>
              <button type="button" class="btn" @click="turnTo(1)">Go to the first page</button>
            </template>
            <template v-else-if="query">
              <h2>Nothing found for “{{ query }}”</h2>
              <p>Check the spelling, or search for fewer tags at once.</p>
              <router-link class="btn" :to="searchFor('')">Show all posts</router-link>
            </template>
            <h2 v-else>There are no posts here yet</h2>
          </section>
        </template>
        <p v-if="loading && !post && !found" class="visitor-count" role="status">Loading...</p>
      </div>
    </template>
  </div>
</template>

<script setup>
import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { booruSearchTag } from '../boorus'
import { linkFrom, PublishedGrid, PublishedPost } from '../posts'
import { Pagination, serverTime } from '../ui'
import AddToMine from './AddToMine.vue'
import { usePublicBooru } from './usePublicBooru.js'
import VisitorSearch from './VisitorSearch.vue'

// Somebody's public booru, for anyone with its address. Nothing here knows or
// asks who is looking.
const {
  name, query, page, postId, booru, found, post, loading, problem,
  hasPrevious, hasNext, step, load, addressOf, searchFor, open, close, goToPage, search,
} = usePublicBooru()

const PROBLEMS = {
  'no-booru': { title: 'There is no booru here', text: 'It may have been closed, or the address has a typing mistake.' },
  'no-post': { title: 'This post is not here', text: 'It may have been removed, or it is no longer public.' },
  busy: { title: 'Too many requests', text: 'This server gets more requests from your address than it answers at once. Wait a moment, then go on.' },
  search: { title: 'This search does not work here', text: 'Try it with plain tags.' },
  failed: { title: 'The posts could not be loaded', text: 'The server did not answer. Check your connection, or try again later.' },
}

const title = computed(() => booru.value?.title || name.value)
const address = computed(() => `${window.location.origin}/b/${name.value}`)
const contact = computed(() => linkFrom(booru.value?.contact, { mail: true }))
const plural = (count, one, many) => `${Number(count || 0).toLocaleString()} ${count === 1 ? one : many}`
const day = (time) => serverTime(time).toLocaleDateString(undefined, { dateStyle: 'medium' })

// The tab's name, until the visitor goes on to the rest of the app.
watch(booru, () => { if (booru.value) document.title = title.value })
onBeforeUnmount(() => { document.title = 'NekoBooru ~ nyaa' })

// Counts down what the server asked to wait.
const waiting = ref(0)
let countdown = null
const againLabel = computed(() => (waiting.value > 0 ? `Try again in ${waiting.value} s` : 'Try again'))
watch(problem, (now) => {
  clearInterval(countdown)
  waiting.value = now?.seconds || 0
  if (waiting.value) countdown = setInterval(() => { if ((waiting.value -= 1) <= 0) clearInterval(countdown) }, 1000)
})
onBeforeUnmount(() => clearInterval(countdown))

const results = ref(null)
const searchBox = ref(null)
const back = ref(null)

// Opening a post starts at its top; closing it goes back to where its picture is.
let leftAt = 0
function openPost(one) {
  leftAt = window.scrollY
  open(one)
}
watch(post, async (now, last) => {
  await nextTick()
  if (now && !last) {
    window.scrollTo(0, 0)
    back.value?.focus({ preventScroll: true })
  } else if (last && !now) {
    window.scrollTo(0, leftAt)
    results.value?.querySelector(`[data-post="${CSS.escape(String(last.id))}"]`)?.focus()
  }
})

function turnTo(to) {
  goToPage(to)
  results.value?.scrollIntoView()
}

function onKeydown(event) {
  const { target, key } = event
  if (event.defaultPrevented || event.metaKey || event.ctrlKey || event.altKey) return
  if (/^(input|textarea|select|video)$/i.test(target?.tagName || '')) return
  if (key === '/') searchBox.value?.focus()
  else if (postId.value && key === 'Escape') close()
  else if (postId.value && key === 'ArrowLeft') step(-1)
  else if (postId.value && key === 'ArrowRight') step(1)
  else return
  event.preventDefault()
}
onMounted(() => window.addEventListener('keydown', onKeydown))
onBeforeUnmount(() => window.removeEventListener('keydown', onKeydown))
</script>

<style scoped>
.visitor {
  display: grid;
  grid-template-columns: minmax(0, 1fr);
  gap: 1.75rem;
}

.visitor-head {
  display: grid;
  grid-template-columns: minmax(0, 1fr);
  gap: 0.9rem;
}

/* The owner's title is the one loud thing beside the pictures. */
.visitor-head h1 {
  font-size: clamp(1.9rem, 1.2rem + 3.2vw, 3.6rem);
  font-weight: 800;
  letter-spacing: -0.03em;
  line-height: 1.05;
  overflow-wrap: anywhere;
}

.visitor-head h1 a {
  color: inherit;
}

.visitor-head.small h1 {
  font-size: 1.6rem;
  letter-spacing: -0.02em;
}

.visitor-description {
  max-width: 65ch;
  white-space: pre-line;
  overflow-wrap: anywhere;
}

.visitor-facts {
  display: flex;
  flex-wrap: wrap;
  gap: 0.25rem 1.5rem;
  color: var(--text-secondary);
  font-size: 0.9rem;
  overflow-wrap: anywhere;
}

.visitor-results {
  scroll-margin-top: 1rem;
}

.visitor-count {
  margin-bottom: 0.75rem;
  color: var(--text-secondary);
  overflow-wrap: anywhere;
}

.visitor-problem,
.visitor-alone {
  display: grid;
  gap: 0.75rem;
  justify-items: start;
  max-width: 34rem;
  overflow-wrap: anywhere;
}

.visitor-alone {
  margin: 18vh auto 0;
}

.visitor-problem a.btn {
  color: white;
}

.visitor-steps {
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 0.5rem;
}

.visitor-steps > :first-child {
  grid-column: 1 / -1;
}

.visitor :is(a, button):focus-visible {
  outline: 3px solid var(--accent);
  outline-offset: 2px;
}

@media (max-width: 480px) {
  .visitor-steps .btn {
    min-height: 44px;
  }
}
</style>
