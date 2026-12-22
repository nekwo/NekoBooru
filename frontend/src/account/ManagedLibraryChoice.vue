<template>
  <label v-if="auth.managesServerLibrary" class="managed-library">
    <span>{{ label }}</span>
    <select v-model="library" :disabled="disabled" data-test="managed-library">
      <option value="mine">My library</option>
      <option value="server">Server library</option>
    </select>
  </label>
</template>

<script setup>
import { useAuthStore } from './auth.js'

// Whose tags or pools a screen is about. Only an admin has a choice: the server
// library's are theirs to look after, everyone else has just their own.
defineProps({
  label: { type: String, default: 'Library' },
  disabled: { type: Boolean, default: false },
})
const library = defineModel({ type: String, default: 'mine' })

const auth = useAuthStore()
</script>

<style scoped>
.managed-library {
  display: flex;
  align-items: center;
  gap: 0.5rem;
  color: var(--text-primary);
}

.managed-library select {
  width: auto;
  max-width: 100%;
}
</style>
