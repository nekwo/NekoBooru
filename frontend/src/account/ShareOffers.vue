<template>
  <aside v-if="shares.offeredToMe.length" class="share-offers" aria-label="Libraries offered to you">
    <p v-for="name in shares.offeredToMe" :key="name">
      <span><strong>{{ name }}</strong> wants to share a library with you. You see nothing of it until you accept.</span>
      <button type="button" class="btn btn-sm" :aria-label="`Accept the library of ${name}`" :disabled="busy" @click="answer(name, false)">Accept</button>
      <button type="button" class="btn btn-secondary btn-sm" :aria-label="`Decline the library of ${name}`" :disabled="busy" @click="answer(name, true)">Decline</button>
    </p>
    <p v-if="problem" role="alert">{{ problem }}</p>
  </aside>
</template>

<script setup>
import { onMounted, ref, watch } from 'vue'
import { useRoute } from 'vue-router'
import { useSharesStore } from './shares.js'

const shares = useSharesStore()
const route = useRoute()
const busy = ref(false)
const problem = ref('')

async function answer(name, declined) {
  busy.value = true
  problem.value = ''
  try {
    await shares.answer(name, declined)
  } catch (error) {
    problem.value = `That did not work: ${error.message}`
  } finally {
    busy.value = false
  }
}

onMounted(shares.refresh)
watch(() => route.path, shares.refresh)
</script>

<style scoped>
.share-offers {
  display: grid;
  gap: 0.4rem;
  padding: 0.6rem 1.5rem;
  border-bottom: 1px solid var(--border);
  background: var(--accent-soft);
  font-size: 0.9rem;
}

.share-offers p {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 0.4rem 0.6rem;
}

.share-offers span {
  overflow-wrap: anywhere;
}

@media (max-width: 480px) {
  .share-offers {
    padding: 0.6rem 0.75rem;
  }
}
</style>
