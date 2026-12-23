<template>
  <div class="explore">
    <header class="explore-head">
      <h1>Boorus</h1>
      <nav v-if="auth.canBrowseBoorus" aria-label="Boorus">
        <router-link v-for="[to, label] in PARTS" :key="to" :to="to" :aria-current="to === part ? 'page' : undefined">{{ label }}</router-link>
      </nav>
    </header>
    <section v-if="!auth.canBrowseBoorus" class="explore-off">
      <h2>You cannot look at other boorus here yet</h2>
      <p v-if="auth.isAdmin">
        Turn on “Enable booru search” in <router-link to="/settings">Settings</router-link>, under Search and tags. Then open the link you followed once more.
      </p>
      <p v-else>An admin of this NekoBooru has to allow it. Ask them, and then open the link you followed once more.</p>
      <p v-if="route.hash">Your invite was not used. It still works.</p>
    </section>
    <MyBoorus v-else-if="part === '/explore'" />
    <FindMore v-else-if="part === '/explore/find'" />
    <NewPosts v-else />
  </div>
</template>

<script setup>
import { computed } from 'vue'
import { useRoute } from 'vue-router'
import { useAuthStore } from '../account'
import FindMore from './FindMore.vue'
import MyBoorus from './MyBoorus.vue'
import NewPosts from './NewPosts.vue'

// The NekoBoorus of other people: yours, more to add, and what is new on them.
const PARTS = [['/explore', 'My boorus'], ['/explore/find', 'Find more'], ['/explore/new', 'New posts']]
const auth = useAuthStore()
const route = useRoute()
const part = computed(() => (route.params.part ? `/explore/${route.params.part}` : '/explore'))
</script>

<style scoped>
.explore {
  display: grid;
  grid-template-columns: minmax(0, 1fr);
  gap: 2rem;
  max-width: 72rem;
  margin: 0 auto;
}

.explore-off {
  display: grid;
  gap: 0.75rem;
  max-width: 65ch;
}

.explore-off a {
  text-decoration: underline;
}

.explore-head {
  display: flex;
  flex-wrap: wrap;
  align-items: baseline;
  gap: 0.5rem 2.5rem;
}

.explore-head h1 {
  font-size: clamp(1.9rem, 1.4rem + 2vw, 2.75rem);
  font-weight: 800;
  letter-spacing: -0.03em;
  line-height: 1.1;
}

nav {
  display: flex;
  flex-wrap: wrap;
  gap: 0.25rem 1.5rem;
}

nav a {
  padding: 0.35rem 0;
  border-bottom: 3px solid transparent;
  color: var(--text-secondary);
  font-weight: 600;
}

nav a:hover {
  color: var(--text-primary);
}

nav a[aria-current] {
  border-bottom-color: var(--coral);
  color: var(--text-primary);
}

nav a:focus-visible {
  outline: 3px solid var(--accent);
  outline-offset: 2px;
}
</style>
