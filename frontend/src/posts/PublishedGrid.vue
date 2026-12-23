<template>
  <ul class="wall">
    <li v-for="(post, index) in posts" :key="post.fileUrl || post.id" class="tile" :style="{ '--ratio': ratioOf(post) }">
      <component
        :is="addressOf ? 'a' : 'button'"
        :type="addressOf ? undefined : 'button'"
        :href="addressOf?.(post)"
        :data-post="post.id"
        class="tile-open"
        @click="open(post, $event)"
      >
        <img
          :src="post.thumbUrl"
          :alt="describePost(post)"
          :loading="index < FIRST_ON_SCREEN ? 'eager' : 'lazy'"
          decoding="async"
        />
        <span v-if="kindOf(post) === 'video'" class="tile-kind">&#9658; {{ lengthOf(post) }}</span>
        <span v-else-if="kindOf(post) === 'gif'" class="tile-kind">GIF</span>
      </component>
    </li>
  </ul>
</template>

<script setup>
import { describePost, kindOf, lengthOf } from './publishedPost.js'
import { mediaRatio } from './thumbFrame.js'

// Published posts as visitors see them: rows of pictures in their own shape. The
// public page and the preview in the settings both show this.
const props = defineProps({
  posts: { type: Array, required: true },
  // The address of one post, for a link that can be opened in a tab; without it a card is a button.
  addressOf: { type: Function, default: null },
})
const emit = defineEmits(['open'])

const FIRST_ON_SCREEN = 12

// A strip of a comic must not become a hairline, nor a panorama a row of its own.
function ratioOf(post) {
  return Math.min(2.4, Math.max(0.5, mediaRatio(post.width, post.height) || 1)).toFixed(3)
}

function open(post, event) {
  // A new tab or window, as with any link.
  if (props.addressOf && (event.metaKey || event.ctrlKey || event.shiftKey || event.altKey)) return
  event.preventDefault()
  emit('open', post)
}
</script>

<style scoped>
/* Every picture of a row gets the same height: each takes room by its own shape. */
.wall {
  --row: var(--wall-row, 230px);
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
  list-style: none;
}

/* Fills the last row, so that its pictures stay the size of the others. */
.wall::after {
  content: '';
  flex: 1000 1 0;
}

.tile {
  flex: var(--ratio) 1 calc(var(--ratio) * var(--row));
  aspect-ratio: var(--ratio);
  max-width: calc(var(--ratio) * var(--row) * 1.8);
}

.tile-open {
  position: relative;
  display: block;
  width: 100%;
  height: 100%;
  padding: 0;
  border: none;
  overflow: hidden;
  border-radius: 3px;
  background: var(--bg-tertiary);
}

.tile-open:focus-visible {
  outline: 3px solid var(--accent);
  outline-offset: 2px;
}

.tile-open img {
  display: block;
  width: 100%;
  height: 100%;
  object-fit: cover;
}

.tile-kind {
  position: absolute;
  right: 6px;
  bottom: 6px;
  padding: 0.05rem 0.4rem;
  border-radius: 3px;
  background: rgba(0, 0, 0, 0.72);
  color: #fff;
  font-size: 0.75rem;
  font-variant-numeric: tabular-nums;
}

@media (max-width: 768px) {
  .wall {
    --row: var(--wall-row, 108px);
    gap: 4px;
  }
}
</style>
