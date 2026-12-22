<template>
  <div class="picture">
    <p v-if="!shape" class="note">The file could not be shown.</p>
    <video v-else-if="shape === 'video'" :src="address" controls preload="metadata" @error="showNext"></video>
    <a v-else :href="address" target="_blank" rel="noopener" title="Open the file">
      <img :src="address" alt="The reported picture" loading="lazy" @error="showNext" />
    </a>
  </div>
</template>

<script setup>
import { computed, ref } from 'vue'
import { api } from '../api'

const props = defineProps({
  report: { type: Object, required: true },
})

const address = computed(() => api.reportFileUrl(props.report.id))
// The answer need not say what the file is: what cannot be shown as a picture is tried as a video.
const shape = ref('picture')

function showNext() {
  shape.value = shape.value === 'picture' ? 'video' : ''
}
</script>

<style scoped src="./admin.css"></style>

<style scoped>
.picture {
  display: grid;
  place-items: center;
  min-height: 8rem;
  border-radius: 0.5rem;
  background: var(--bg-secondary);
  overflow: hidden;
}

.picture img,
.picture video {
  display: block;
  max-width: 100%;
  max-height: 16rem;
}
</style>
