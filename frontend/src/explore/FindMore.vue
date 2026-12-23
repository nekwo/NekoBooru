<template>
  <section class="find">
    <p class="intro">
      These boorus are from people on this server who want theirs to be found, from the list its admins keep, and from
      the owners of your boorus, who added them themselves. Nobody else puts anything here.
    </p>
    <p v-if="state === 'loading'" class="quiet" role="status">Looking for boorus...</p>
    <div v-else-if="state === 'failed'" class="row">
      <p class="problem" role="alert">{{ problem }}</p>
      <button type="button" class="btn btn-secondary btn-sm" @click="load">Try again</button>
    </div>
    <p v-else-if="!groups.length">
      There is nothing to show yet. If somebody gave you the address of their booru, add it under
      <router-link to="/explore">My boorus</router-link>.
    </p>
    <template v-else>
      <p v-if="problem" class="problem" role="alert">{{ problem }}</p>
      <section v-for="group in groups" :key="group.title">
        <h2>{{ group.title }}</h2>
        <ul class="entries">
          <li v-for="booru in group.boorus" :key="booru.address">
            <p v-if="hidden[booru.address]" class="row">
              “{{ booru.title }}” is hidden{{ hidden[booru.address] === 'everyone' ? ' for everyone here' : '' }}.
              <button type="button" class="btn btn-secondary btn-sm" :disabled="busy" @click="show(booru)">Undo</button>
            </p>
            <template v-else>
              <div class="entry-head">
                <div class="entry-name">
                  <h3>{{ booru.title }}</h3>
                  <p class="quiet">{{ shownAddress(booru) }}<template v-if="booru.adult">, has adult pictures</template></p>
                </div>
                <div class="row">
                  <router-link v-if="isHere(booru)" class="btn btn-sm" :to="booru.address">Open it</router-link>
                  <router-link v-else-if="mine.has(booru.address)" class="btn btn-secondary btn-sm" :to="searchOn(mine.get(booru.address))">Search it</router-link>
                  <button v-else type="button" class="btn btn-sm" :aria-expanded="preview.address.value === booru.address" @click="preview.look(booru.address)">Look at it</button>
                  <button type="button" class="btn btn-secondary btn-sm" :disabled="busy" @click="hide(booru)">Hide</button>
                  <button v-if="auth.isAdmin" type="button" class="btn btn-secondary btn-sm" :disabled="busy" @click="hide(booru, true)">Hide for everyone</button>
                </div>
              </div>
              <p v-if="booru.note" class="note">{{ booru.note }}</p>
              <p v-if="booru.via" class="quiet">On the list of “{{ booru.via }}”</p>
              <BooruPreview v-if="preview.address.value === booru.address" :preview="preview" @close="preview.close" />
            </template>
          </li>
        </ul>
      </section>
    </template>
    <details v-if="hiddenBefore.length">
      <summary>{{ hiddenBefore.length }} hidden</summary>
      <ul class="entries">
        <li v-for="booru in hiddenBefore" :key="`${booru.address} ${booru.everyone}`" class="row">
          <span class="hidden-address">{{ shownAddress(booru) }}{{ booru.everyone ? ', hidden for everyone here' : '' }}</span>
          <button type="button" class="btn btn-secondary btn-sm" :disabled="busy" @click="showAgain(booru)">Show again</button>
        </li>
      </ul>
    </details>
  </section>
</template>

<script setup>
import { computed, onMounted, reactive, ref } from 'vue'
import { savedBoorusApi } from '../api'
import { useAuthStore } from '../account'
import { useSavedBoorusStore } from '../boorus'
import BooruPreview from './BooruPreview.vue'
import { inWords, shortAddress } from './refusals.js'
import { searchOn } from './searchOn.js'
import { usePreview } from './usePreview.js'

const auth = useAuthStore()
const saved = useSavedBoorusStore()
const preview = usePreview()

const state = ref('loading') // 'loading', 'ready' or 'failed'
const problem = ref('')
const found = ref({ here: [], listed: [], neighbours: [] })
const busy = ref(false)
// Hidden just now, with a way back: address -> 'me' or 'everyone'.
const hidden = reactive({})

// Hidden on an earlier visit.
const hiddenBefore = ref([])

const mine = computed(() => new Map(saved.boorus.map((booru) => [booru.address, booru])))
// One of this server's own: its address is the path of its page here.
const isHere = ({ address }) => address.startsWith('/')
const shownAddress = ({ address }) => shortAddress(new URL(address, window.location.origin))
const groups = computed(() => [
  { title: 'On this server', boorus: found.value.here },
  { title: 'On this server’s list', boorus: found.value.listed },
  { title: 'Added by the owners of your boorus', boorus: found.value.neighbours },
].filter(({ boorus }) => boorus.length))

async function load() {
  state.value = 'loading'
  problem.value = ''
  try {
    const [{ here = [], listed = [], neighbours = [] }, { boorus }] = await Promise.all([savedBoorusApi.find(), savedBoorusApi.getHidden()])
    hiddenBefore.value = boorus || []
    // One that is on the list need not be told twice.
    const known = new Set(listed.map(({ address }) => address))
    found.value = { here, listed, neighbours: neighbours.filter(({ address }) => !known.has(address) && known.add(address)) }
    state.value = 'ready'
  } catch (error) {
    problem.value = inWords(error)
    state.value = 'failed'
  }
}
onMounted(load)

async function tell(what) {
  busy.value = true
  problem.value = ''
  try {
    await what()
  } catch (error) {
    problem.value = inWords(error)
  } finally {
    busy.value = false
  }
}

function hide({ address, title }, everyone = false) {
  if (everyone && !window.confirm(`Hide “${title}” for everyone on this server? Nobody here finds it on this page any more. Who has added it keeps it.`)) return
  tell(async () => {
    await savedBoorusApi.hide(address, everyone)
    hidden[address] = everyone ? 'everyone' : 'me'
  })
}

function showAgain({ address, everyone }) {
  tell(async () => {
    await savedBoorusApi.unhide(address, everyone)
    await load()
  })
}

function show({ address }) {
  tell(async () => {
    await savedBoorusApi.unhide(address, hidden[address] === 'everyone')
    delete hidden[address]
  })
}
</script>

<style scoped src="./explore.css"></style>

<style scoped>
.find {
  display: grid;
  grid-template-columns: minmax(0, 1fr);
  gap: 1.5rem;
}

.intro {
  max-width: 65ch;
  color: var(--text-secondary);
}

.find h2 {
  margin-bottom: 0.75rem;
}

.hidden-address {
  overflow-wrap: anywhere;
}

.note {
  max-width: 65ch;
  overflow-wrap: anywhere;
}
</style>
