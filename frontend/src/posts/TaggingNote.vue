<template>
  <p v-if="now" class="tagging-note" :class="{ failed: now.state === 'failed' }" role="status">
    <template v-if="now.state === 'failed'">
      The AI could not tag this post{{ now.message ? `: ${now.message}` : '.' }}
      <button v-if="mayDo('useAi')" type="button" class="btn btn-secondary btn-sm" :disabled="asking" @click="tryAgain">Try again</button>
      <span v-if="problem" role="alert">{{ problem }}</span>
    </template>
    <template v-else>{{ now.state === 'running' ? 'The AI is looking at this post.' : `Waiting for the AI.${now.message ? ` ${now.message}` : ''}` }} Its tags appear here by themselves.</template>
  </p>
</template>

<script setup>
import { computed, ref } from 'vue'
import { mayDo } from '../account'
import { useTaggingStore } from './tagging.js'

// Says that a post's AI tags are still coming, or did not come. Nothing once they are there.
const props = defineProps({
  postId: { type: Number, required: true },
})

const tagging = useTaggingStore()
const now = computed(() => tagging.states[props.postId])
const asking = ref(false)
const problem = ref('')

async function tryAgain() {
  asking.value = true
  problem.value = ''
  try {
    await tagging.tryAgain(props.postId)
  } catch (error) {
    problem.value = error.message
  } finally {
    asking.value = false
  }
}
</script>

<style scoped>
.tagging-note {
  margin: 0 0 0.6rem;
  color: var(--text-secondary);
  font-size: 0.85rem;
  overflow-wrap: anywhere;
}

.tagging-note.failed {
  color: var(--coral);
}

.tagging-note .btn {
  margin-left: 0.35rem;
}
</style>
