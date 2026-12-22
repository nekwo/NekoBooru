<template>
  <nav class="settings-nav" aria-label="Settings groups">
    <button
      v-for="group in groups"
      :key="group.id"
      type="button"
      :class="{ active: group.id === activeId }"
      :aria-current="group.id === activeId ? 'true' : undefined"
      @click="$emit('select', group.id)"
    >
      <span class="nav-title">{{ group.title }}</span>
      <span class="nav-hint">{{ group.hint }}</span>
    </button>
  </nav>
</template>

<script setup>
defineProps({
  groups: { type: Array, required: true },
  activeId: { type: String, default: '' },
})
defineEmits(['select'])
</script>

<style scoped>
.settings-nav {
  display: grid;
  gap: 0.25rem;
}

.settings-nav button {
  display: grid;
  padding: 0.6rem 0.85rem;
  border: none;
  border-radius: 0.5rem;
  background: none;
  color: var(--text-primary);
  text-align: left;
}

.settings-nav button:hover {
  background: var(--bg-tertiary);
}

.settings-nav button.active {
  background: var(--accent-soft);
}

.nav-title {
  font-size: 0.95rem;
  font-weight: 600;
}

.active .nav-title {
  color: var(--settings-link);
}

.nav-hint {
  color: var(--text-secondary);
  font-size: 0.8rem;
}

@media (max-width: 860px) {
  .settings-nav {
    display: flex;
    flex-wrap: wrap;
    gap: 0.4rem;
  }

  .settings-nav button {
    min-height: 2.75rem;
    align-content: center;
    padding: 0.4rem 0.85rem;
    background: var(--bg-card);
    border: 1px solid var(--border);
  }

  .settings-nav button.active {
    background: var(--accent-soft);
    border-color: var(--accent);
  }

  .nav-hint {
    display: none;
  }
}
</style>
