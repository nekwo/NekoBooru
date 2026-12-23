<template>
  <section class="mine">
    <form class="add-form" @submit.prevent="look">
      <label for="add-booru">Add a booru by its address or an invite link</label>
      <div class="row">
        <input
          id="add-booru"
          v-model.trim="address"
          type="text"
          inputmode="url"
          placeholder="https://example.org/b/name"
          autocapitalize="off"
          autocomplete="off"
          spellcheck="false"
        />
        <button type="submit" class="btn" :class="{ 'btn-secondary': preview.state.value }" :disabled="!address || preview.state.value === 'loading'">Look at it</button>
      </div>
    </form>
    <BooruPreview :preview="preview" @added="onAdded" @close="close" />
    <p v-if="added" class="row" role="status">
      “{{ added.title || added.name }}” is one of your boorus now.
      <router-link :to="searchOn(added)">Search it</router-link>
    </p>
    <p v-if="problem" class="problem" role="alert">{{ problem }}</p>

    <p v-if="saved.state === 'loading'" class="quiet" role="status">Loading your boorus...</p>
    <div v-else-if="saved.state === 'failed'" class="row">
      <p class="problem" role="alert">Your boorus could not be loaded.</p>
      <button type="button" class="btn btn-secondary btn-sm" @click="saved.load">Try again</button>
    </div>
    <div v-else-if="!saved.boorus.length" class="none">
      <h2>No boorus yet</h2>
      <p>
        Other people’s NekoBoorus show up here with their newest pictures. You can then search and import from them
        on the Posts page, next to your own library.
      </p>
      <router-link to="/explore/find">Find some to add</router-link>
    </div>
    <ul v-else class="entries">
      <BooruShelf
        v-for="(booru, index) in saved.boorus"
        :key="booru.id"
        :booru="booru"
        :first="index === 0"
        :last="index === saved.boorus.length - 1"
        :busy="busy"
        @move="move(index, $event)"
        @remove="remove(booru)"
      />
    </ul>
  </section>
</template>

<script setup>
import { onMounted, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { savedBoorusApi } from '../api'
import { useSavedBoorusStore } from '../boorus'
import BooruPreview from './BooruPreview.vue'
import BooruShelf from './BooruShelf.vue'
import { inWords } from './refusals.js'
import { searchOn } from './searchOn.js'
import { usePreview } from './usePreview.js'

const saved = useSavedBoorusStore()
const route = useRoute()
const router = useRouter()

const preview = usePreview()
const address = ref('')
const added = ref(null)
const busy = ref(false)
const problem = ref('')

function look() {
  added.value = null
  preview.look(address.value)
}

// Another page may send an address here (/explore?add=...). It is only looked at: a
// link must not be able to add anything. The code of an invite stays behind the #,
// where no server writes it down.
watch(() => [route.query.add, route.hash], ([add, hash]) => {
  if (!add) return
  address.value = String(add) + (String(add).includes('#') ? '' : hash)
  look()
}, { immediate: true })

function close() {
  preview.close()
  address.value = ''
  if (route.query.add) router.replace('/explore')
}

function onAdded(booru) {
  close()
  added.value = booru
}

onMounted(saved.load)

// Shown at once; put back when the server did not take it.
async function move(index, by) {
  const before = saved.boorus
  const list = [...before]
  list.splice(index + by, 0, ...list.splice(index, 1))
  busy.value = true
  problem.value = ''
  saved.adopt(list.map((booru, order) => ({ ...booru, order })))
  try {
    await savedBoorusApi.setOrder(list.map(({ id }) => id))
  } catch (error) {
    saved.adopt(before)
    problem.value = `The order was not saved: ${inWords(error)}`
  } finally {
    busy.value = false
  }
}

async function remove(booru) {
  const again = booru.private ? 'To have it back you need a new invite link.' : 'You can add it again at any time.'
  if (!window.confirm(`Remove “${booru.title || booru.name}” from your boorus? What you imported from it stays. ${again}`)) return
  busy.value = true
  problem.value = ''
  try {
    await savedBoorusApi.remove(booru.id)
    if (added.value?.id === booru.id) added.value = null
    await saved.load()
  } catch (error) {
    problem.value = `It was not removed: ${inWords(error)}`
  } finally {
    busy.value = false
  }
}
</script>

<style scoped src="./explore.css"></style>

<style scoped>
.mine {
  display: grid;
  grid-template-columns: minmax(0, 1fr);
  gap: 1.25rem;
}

.add-form {
  display: grid;
  gap: 0.4rem;
}

.add-form input {
  flex: 1 1 18rem;
  max-width: 36rem;
  min-width: 0;
}

.none {
  display: grid;
  gap: 0.5rem;
  justify-items: start;
  max-width: 38rem;
  padding: 1.5rem 0;
}
</style>
