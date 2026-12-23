<template>
  <section class="new">
    <p v-if="state === 'loading'" class="quiet" role="status">Loading...</p>
    <div v-else-if="state === 'failed'" class="row">
      <p class="problem" role="alert">{{ problem }}</p>
      <button type="button" class="btn btn-secondary btn-sm" @click="load">Try again</button>
    </div>
    <div v-else-if="!saved.boorus.length" class="none">
      <h2>Nothing to follow yet</h2>
      <p>Add a booru first. You can then follow a search on it, and see here what is new.</p>
      <router-link to="/explore">Add a booru</router-link>
    </div>
    <template v-else>
      <form class="follow-form" @submit.prevent="add">
        <p>Follow a search on one of your boorus. Your server looks for new posts about once an hour.</p>
        <div class="row">
          <select v-model="booruId" aria-label="Booru">
            <option v-for="booru in saved.boorus" :key="booru.id" :value="booru.id">{{ booru.title || booru.name }}</option>
          </select>
          <input v-model.trim="q" type="text" placeholder="Tags, or nothing for every new post" aria-label="Tags to follow" autocapitalize="off" autocomplete="off" spellcheck="false" />
          <button type="submit" class="btn" :disabled="busy">Follow</button>
        </div>
      </form>
      <p v-if="problem" class="problem" role="alert">{{ problem }}</p>

      <ul v-if="follows.length" class="follows">
        <li v-for="one in follows" :key="one.id">
          <span class="follow-name">
            <router-link v-if="booruOf(one)" :to="searchOn(booruOf(one), one.q)">{{ one.q || 'Every post' }}</router-link>
            <template v-else>{{ one.q || 'Every post' }}</template>
            <small>on {{ booruOf(one)?.title || booruOf(one)?.name || 'a booru you removed' }}, {{ lookedAt(one) }}</small>
            <small v-if="one.problem" class="problem">{{ one.problem }}</small>
          </span>
          <strong>{{ one.newCount ? `${one.newCount} new` : 'Nothing new' }}</strong>
          <span class="row">
            <button v-if="one.newCount" type="button" class="btn btn-secondary btn-sm" :disabled="busy" @click="markSeen(one)">Seen</button>
            <button type="button" class="btn btn-secondary btn-sm" :disabled="busy" :aria-label="`Stop following ${one.q || 'every post'}`" @click="unfollow(one)">Stop</button>
          </span>
        </li>
      </ul>

      <template v-if="found.posts.length">
        <div class="entry-head">
          <h2>{{ total ? `${total.toLocaleString()} new post${total === 1 ? '' : 's'}` : 'New posts' }}</h2>
          <button type="button" class="btn btn-secondary" :disabled="busy" @click="markSeen()">I have seen all of these</button>
        </div>
        <p v-if="leftOut" class="quiet">{{ leftOut }} on this page {{ leftOut === 1 ? 'has a rating' : 'have ratings' }} you do not show.</p>
        <PublishedGrid :posts="shown" :address-of="addressOf" @open="open" />
        <Pagination v-if="found.pages > 1" :model-value="found.page" :pages="found.pages" @update:model-value="turnTo" />
      </template>
      <p v-else-if="follows.length" class="quiet">You have seen everything that is new.</p>
    </template>
  </section>
</template>

<script setup>
import { computed, onMounted, ref, watch } from 'vue'
import { useRouter } from 'vue-router'
import { loadAdapter, useBooruPostContextStore, useSavedBoorusStore } from '../boorus'
import { loadSafetyFilter, PublishedGrid } from '../posts'
import { Pagination, serverTime } from '../ui'
import { searchOn } from './searchOn.js'
import { useFollows } from './useFollows.js'

const router = useRouter()
const saved = useSavedBoorusStore()
const context = useBooruPostContextStore()
const { state, problem, busy, follows, found, total, booruOf, load, turnTo, follow, unfollow, markSeen } = useFollows()
onMounted(load)

const booruId = ref(null)
const q = ref('')
watch(() => saved.boorus, (boorus) => {
  if (!boorus.some(({ id }) => id === booruId.value)) booruId.value = boorus[0]?.id ?? null
}, { immediate: true })

async function add() {
  if (await follow(booruId.value, q.value)) q.value = ''
}

const lookedAt = ({ checkedAt }) => (checkedAt
  ? `looked at ${serverTime(checkedAt).toLocaleString([], { dateStyle: 'short', timeStyle: 'short' })}`
  : 'not looked at yet')

// Which booru a post is on, by the search that found it.
const sourceOf = (post) => {
  const one = follows.value.find(({ id }) => id === (post.follow?.id ?? post.follow))
  return one && booruOf(one)?.source
}
// The ratings unticked on the Posts page stay away here, too.
const ratings = loadSafetyFilter()
const known = computed(() => found.value.posts.filter(sourceOf))
const shown = computed(() => known.value.filter((post) => ratings[post.rating] ?? ratings.unsafe))
const leftOut = computed(() => known.value.length - shown.value.length)
const addressOf = (post) => router.resolve({ name: 'booru-post', params: { site: sourceOf(post), id: post.id } }).href

// Opens the post page, with these posts to go on to.
async function open(post) {
  const posts = await Promise.all(shown.value.map(async (one) => (await loadAdapter(sourceOf(one))).normalize(one)))
  context.open(posts.filter(Boolean))
  router.push(addressOf(post))
}
</script>

<style scoped src="./explore.css"></style>

<style scoped>
.new,
.follow-form {
  display: grid;
  grid-template-columns: minmax(0, 1fr);
  gap: 1.5rem;
}

.follow-form {
  gap: 0.6rem;
}

.follow-form input {
  flex: 1 1 14rem;
  max-width: 28rem;
  min-width: 0;
}

.follow-form select {
  max-width: 16rem;
}

.none {
  display: grid;
  gap: 0.5rem;
  justify-items: start;
}

.follows {
  list-style: none;
}

.follows li {
  display: grid;
  grid-template-columns: minmax(0, 1fr) auto auto;
  align-items: center;
  gap: 0.5rem 1.25rem;
  padding: 0.6rem 0;
  border-top: 1px solid var(--border);
}

.follow-name {
  overflow-wrap: anywhere;
}

.follow-name small {
  display: block;
  color: var(--text-secondary);
}

.follow-name small.problem {
  color: var(--coral);
}

.follows strong {
  font-variant-numeric: tabular-nums;
}

@media (max-width: 600px) {
  .follows li {
    grid-template-columns: minmax(0, 1fr) auto;
  }

  .follow-name {
    grid-column: 1 / -1;
  }
}
</style>
