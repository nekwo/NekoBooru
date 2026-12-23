<template>
  <div class="add-to-mine">
    <div v-if="home && !asking" class="add-row">
      <a class="btn" :href="addPage(home, address)" target="_blank" rel="noopener noreferrer">Add to my NekoBooru</a>
      <button type="button" class="add-change" @click="ask">Yours is not {{ shortHome }}?</button>
    </div>
    <button v-else-if="!asking" type="button" class="btn" @click="ask">Add to my NekoBooru</button>
    <form v-else @submit.prevent="go">
      <label for="own-nekobooru">The address of your own NekoBooru</label>
      <div class="add-row">
        <input
          id="own-nekobooru"
          ref="field"
          v-model="typed"
          type="text"
          inputmode="url"
          placeholder="https://neko.example.org"
          autocapitalize="off"
          autocomplete="url"
          spellcheck="false"
          :aria-invalid="wrong"
        />
        <button type="submit" class="btn">Go there</button>
      </div>
      <p v-if="wrong" class="add-wrong" role="alert">This is no web address. It looks like https://neko.example.org.</p>
      <p v-else class="add-note">It opens there, where you can look at it before you add it. The address is kept in this browser only.</p>
    </form>
  </div>
</template>

<script setup>
import { computed, nextTick, ref } from 'vue'
import { addPage, homeFrom, rememberedHome, rememberHome } from './ownNekoBooru.js'

const props = defineProps({
  // Of the booru, or a whole invite link.
  address: { type: String, required: true },
})

const home = ref(rememberedHome())
const typed = ref(home.value)
const asking = ref(false)
const wrong = ref(false)
const field = ref(null)
const shortHome = computed(() => home.value.replace(/^https?:\/\//, ''))

async function ask() {
  asking.value = true
  await nextTick()
  field.value?.focus()
}

function go() {
  const found = homeFrom(typed.value)
  wrong.value = !found
  if (!found) return
  home.value = found
  rememberHome(found)
  asking.value = false
  window.open(addPage(found, props.address), '_blank', 'noopener,noreferrer')
}
</script>

<style scoped>
.add-to-mine form {
  display: grid;
  gap: 0.4rem;
  max-width: 34rem;
}

.add-row {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 0.6rem;
}

.add-row input {
  flex: 1 1 14rem;
  min-width: 0;
}

.add-change {
  padding: 0.25rem 0;
  border: none;
  background: none;
  color: var(--text-secondary);
  font-size: 0.9rem;
  text-decoration: underline;
}

.add-note {
  color: var(--text-secondary);
  font-size: 0.9rem;
}

.add-wrong {
  color: var(--coral);
}

:is(a, button):focus-visible {
  outline: 3px solid var(--accent);
  outline-offset: 2px;
}
</style>
