<template>
  <span v-if="copies.length || running || message" class="update-tags">
    <button
      v-if="copies.length || running"
      type="button"
      class="btn btn-secondary btn-sm"
      :disabled="running"
      :title="`Add the tags ${section.label} has now to the posts on this page that are in your library. None are removed.`"
      @click="run"
    >
      {{ running ? `Updating tags ${done + 1} of ${total}...` : 'Update tags' }}
    </button>
    <span role="status">{{ message }}</span>
  </span>
</template>

<script setup>
import { computed, ref, watch } from 'vue'

// Adds a booru's current tags to the posts of its page that you have already.
const props = defineProps({
  section: { type: Object, required: true },
  copiesOf: { type: Function, required: true },
  // (copies, onProgress) -> { updated, failed }
  update: { type: Function, required: true },
})

const copies = computed(() => props.copiesOf(props.section.posts))
const running = ref(false)
const done = ref(0)
const total = ref(0)
const message = ref('')

watch(() => props.section.posts.map((post) => post.key).join(), () => { message.value = '' })

const posts = (count) => `${count} ${count === 1 ? 'post' : 'posts'}`

async function run() {
  message.value = ''
  done.value = 0
  total.value = copies.value.length
  running.value = true
  try {
    const { updated, failed } = await props.update(copies.value, (count) => { done.value = count })
    const said = []
    if (updated) said.push(`Tags added to ${posts(updated)}`)
    else if (!failed) said.push('No new tags')
    if (failed) said.push(`${posts(failed)} could not be updated`)
    message.value = said.join(' · ')
  } finally {
    running.value = false
  }
}
</script>

<style scoped>
.update-tags {
  display: inline-flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 0.5rem;
  color: var(--text-muted);
  font-size: 0.85rem;
}
</style>
