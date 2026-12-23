<template>
  <ul class="strip">
    <li v-for="picture in shown" :key="picture.key || picture.thumbUrl" :style="{ aspectRatio: ratioOf(picture) }">
      <component
        :is="picture.key ? 'button' : 'span'"
        :type="picture.key ? 'button' : undefined"
        :aria-label="picture.key ? `Open post ${picture.id}` : undefined"
        class="strip-picture"
        @click="picture.key && $emit('open', picture)"
      >
        <img :src="picture.thumbUrl" alt="" loading="lazy" decoding="async" @error="failed.add(picture.thumbUrl)" />
      </component>
    </li>
  </ul>
</template>

<script setup>
import { computed, reactive } from 'vue'
import { mediaRatio } from '../posts'

// A few of a booru's pictures in one row, each in its own shape. Those of a saved
// booru (with a `key`) can be opened; samples of one not added yet cannot.
const props = defineProps({
  pictures: { type: Array, required: true },
})
defineEmits(['open'])

const failed = reactive(new Set())
const shown = computed(() => props.pictures.filter(({ thumbUrl }) => thumbUrl && !failed.has(thumbUrl)))

function ratioOf({ width, height }) {
  return Math.min(2, Math.max(0.6, mediaRatio(width, height) || 1)).toFixed(3)
}
</script>

<style scoped>
.strip {
  display: flex;
  gap: 4px;
  height: clamp(96px, 14vw, 168px);
  overflow-x: auto;
  overflow-y: hidden;
  scrollbar-width: thin;
  list-style: none;
}

.strip li {
  flex: none;
  height: 100%;
}

.strip-picture {
  display: block;
  width: 100%;
  height: 100%;
  padding: 0;
  border: none;
  background: var(--bg-tertiary);
}

.strip-picture:focus-visible {
  outline: 3px solid var(--accent);
  outline-offset: -3px;
}

.strip img {
  display: block;
  width: 100%;
  height: 100%;
  object-fit: cover;
}
</style>
