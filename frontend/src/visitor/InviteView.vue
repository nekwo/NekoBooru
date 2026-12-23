<template>
  <main class="invite">
    <template v-if="code">
      <h1>You are invited to look at a library</h1>
      <p>
        Somebody on {{ host }} lets you look at their pictures and videos. They are not public: this link is only for you.
        You look at them from your own NekoBooru, where they show up next to your own library.
      </p>
      <AddToMine :address="address" />
      <ul>
        <li>The link works once. Add it where you want to keep it, and do not pass it on.</li>
        <li>You need a NekoBooru of your own, with an account that may browse other boorus.</li>
        <li>Whoever invited you can end this at any time. What you imported by then stays with you.</li>
      </ul>
    </template>
    <template v-else>
      <h1>This invite link is not complete</h1>
      <p>The part after the # is missing. Copy the whole link from the message you got, or ask for a new one.</p>
    </template>
  </main>
</template>

<script setup>
import { computed } from 'vue'
import { useRoute } from 'vue-router'
import AddToMine from './AddToMine.vue'

// What an invite link opens in a browser. The code behind the # is not sent to any
// server from here: only the visitor's own NekoBooru may use it, and only once.
const route = useRoute()
const code = computed(() => route.hash.slice(1))
const { origin, host } = window.location
const address = computed(() => `${origin}/invite#${code.value}`)
</script>

<style scoped>
.invite {
  display: grid;
  gap: 1.25rem;
  justify-items: start;
  max-width: 38rem;
  margin: 14vh auto 0;
}

.invite h1 {
  font-size: clamp(1.7rem, 1.2rem + 2vw, 2.5rem);
  font-weight: 800;
  letter-spacing: -0.02em;
  line-height: 1.15;
}

.invite ul {
  display: grid;
  gap: 0.35rem;
  padding-left: 1.1rem;
  color: var(--text-secondary);
}
</style>
