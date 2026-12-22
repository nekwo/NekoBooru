<template>
  <nav class="settings-nav" aria-label="Settings groups">
    <button
      v-for="group in groups"
      :key="group.id"
      type="button"
      :class="{ active: group.id === activeId, 'no-match': counts && !counts[group.id] }"
      :aria-current="group.id === activeId ? 'true' : undefined"
      @click="$emit('select', group.id)"
    >
      <span class="nav-title">
        {{ group.title }}
        <span v-if="counts?.[group.id]" class="nav-count">{{ counts[group.id] }}</span>
      </span>
      <span class="nav-hint">{{ hintOf(group) }}</span>
    </button>
  </nav>
</template>

<script setup>
import { useAuthStore } from '../account'

defineProps({
  groups: { type: Array, required: true },
  activeId: { type: String, default: '' },
  // Matches per group while searching.
  counts: { type: Object, default: null },
})
defineEmits(['select'])

const authStore = useAuthStore()

function hintOf(group) {
  if (!authStore.isAdmin) return group.memberHint || group.hint
  return (authStore.managed && group.managedHint) || group.hint
}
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

.no-match {
  opacity: 0.6;
}

.nav-title {
  font-size: 0.95rem;
  font-weight: 600;
}

.nav-count {
  color: var(--text-secondary);
  font-weight: 400;
}

.nav-count::before {
  content: '(';
}

.nav-count::after {
  content: ')';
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
