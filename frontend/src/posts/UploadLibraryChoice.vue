<template>
  <label v-if="store.offered" class="upload-library">
    <span>Add to</span>
    <select v-model="store.choice" data-test="upload-library" :disabled="disabled">
      <option v-for="{ value, label } in store.choices" :key="value" :value="value">{{ label }}</option>
    </select>
    <small v-if="store.choice === SERVER">{{ EVERYONE_SEES }}</small>
  </label>
  <p v-else-if="store.isPublic" class="upload-library upload-library-public" data-test="upload-library-public">{{ EVERYONE_SEES }}</p>
</template>

<script setup>
import { EVERYONE_SEES, SERVER, useUploadLibraryStore } from './uploadLibrary.js'

// Nothing at all for an account whose posts can only go in its own library.
defineProps({
  disabled: { type: Boolean, default: false },
})

const store = useUploadLibraryStore()
</script>

<style scoped>
.upload-library {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 0.35rem 0.6rem;
  color: var(--text-primary);
  font-size: 0.9rem;
}

.upload-library select {
  width: auto;
  max-width: 100%;
  padding: 0.4rem 0.6rem;
}

.upload-library small {
  color: var(--text-secondary);
}

.upload-library-public {
  padding: 0.5rem 0.75rem;
  border-left: 3px solid var(--warning);
  border-radius: 0.35rem;
  background: color-mix(in srgb, var(--warning) 10%, var(--bg-card));
}
</style>
