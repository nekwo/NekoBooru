<template>
  <section v-if="preview.state.value" class="booru-preview" aria-label="Preview" aria-live="polite">
    <p v-if="preview.state.value === 'loading'" class="quiet">Looking at {{ shortAddress(preview.address.value) }}...</p>
    <template v-else-if="booru">
      <div class="preview-head">
        <h3>{{ booru.title || booru.name }}</h3>
        <p class="quiet">{{ shortAddress(booru.address || preview.address.value) }}</p>
      </div>
      <p v-if="booru.description" class="preview-description">{{ booru.description }}</p>
      <!-- Before it is used, an invite does not say what it opens. -->
      <p v-if="booru.private">
        This is an invite to somebody’s whole library. It works once, so add it here only if this is where you want it.
        What is in it shows once you have added it.
      </p>
      <p v-else class="preview-facts">
        <span v-if="booru.posts != null">{{ Number(booru.posts).toLocaleString() }} post{{ booru.posts === 1 ? '' : 's' }}</span>
        <span v-if="booru.adult">Has adult pictures</span>
        <span v-if="contact.text">
          Contact:
          <a v-if="contact.url" :href="contact.url" target="_blank" rel="noopener noreferrer nofollow ugc">{{ contact.text }}</a>
          <template v-else>{{ contact.text }}</template>
        </span>
      </p>
      <PictureStrip v-if="booru.samples?.length" :pictures="booru.samples" />
      <div class="row">
        <button v-if="!booru.added" ref="addButton" type="button" class="btn" :disabled="preview.adding.value" @click="add">
          {{ preview.adding.value ? 'Adding...' : 'Add to my boorus' }}
        </button>
        <p v-else>You have added this booru already.</p>
        <button type="button" class="btn btn-secondary" @click="$emit('close')">{{ booru.added ? 'Close' : 'Do not add' }}</button>
      </div>
    </template>
    <div v-if="preview.problem.value" class="row">
      <p class="problem" role="alert">{{ preview.problem.value }}</p>
      <button v-if="!booru" type="button" class="btn btn-secondary btn-sm" @click="preview.look(preview.address.value)">Try again</button>
    </div>
  </section>
</template>

<script setup>
import { computed } from 'vue'
import { linkFrom } from '../posts'
import PictureStrip from './PictureStrip.vue'
import { shortAddress } from './refusals.js'

// A booru somebody may add. What it says about itself was typed by a stranger, so it
// is shown as text and next to the address it really is at.
const props = defineProps({
  // From usePreview().
  preview: { type: Object, required: true },
})
const emit = defineEmits(['added', 'close'])

const booru = computed(() => props.preview.booru.value)
const contact = computed(() => linkFrom(booru.value?.contact, { mail: true }))

async function add() {
  const added = await props.preview.add()
  if (added) emit('added', added)
}
</script>

<style scoped src="./explore.css"></style>

<style scoped>
.booru-preview {
  display: grid;
  grid-template-columns: minmax(0, 1fr);
  gap: 0.75rem;
  padding: 1.25rem;
  border-left: 4px solid var(--accent);
  background: var(--bg-secondary);
}

.preview-head h3 {
  font-size: 1.5rem;
  line-height: 1.2;
}

.preview-head,
.preview-description {
  overflow-wrap: anywhere;
}

.preview-description {
  max-width: 65ch;
  white-space: pre-line;
}

.preview-facts {
  display: flex;
  flex-wrap: wrap;
  gap: 0.25rem 1.5rem;
  color: var(--text-secondary);
  font-size: 0.9rem;
  overflow-wrap: anywhere;
}
</style>
