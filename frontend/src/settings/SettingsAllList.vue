<template>
  <section class="all-settings" aria-labelledby="group-all">
    <h2 id="group-all">All settings</h2>
    <div v-for="group in list" :key="group.id" class="all-group">
      <h3>{{ group.title }}</h3>
      <div v-for="section in group.sections" :key="section.id" class="all-section">
        <h4>{{ section.title }}</h4>
        <ul>
          <li v-for="{ setting, blocker } in section.rows" :key="setting.id">
            <button type="button" @click="$emit('open', blocker || setting)">
              <span class="all-title">{{ setting.title }}</span>
              <span class="all-text">{{ setting.description }}</span>
              <span v-if="blocker" class="all-text all-blocked">Turn on “{{ blocker.title }}” first.</span>
            </button>
          </li>
        </ul>
      </div>
    </div>
  </section>
</template>

<script setup>
defineProps({
  // useSettingsSearch()'s `list`.
  list: { type: Array, required: true },
})
defineEmits(['open'])
</script>

<style scoped>
.all-settings {
  display: grid;
  gap: 1.5rem;
}

.all-group {
  padding: 1.25rem 0.75rem 0.75rem;
  background: var(--bg-card);
  border: 1px solid var(--border);
  border-radius: 0.75rem;
}

h3,
h4 {
  padding: 0 0.75rem;
}

h3 {
  font-size: 1.1rem;
}

h4 {
  margin: 1rem 0 0.25rem;
  color: var(--text-secondary);
  font-size: 0.85rem;
  font-weight: 600;
}

ul {
  list-style: none;
}

button {
  display: grid;
  gap: 0.1rem;
  width: 100%;
  padding: 0.5rem 0.75rem;
  border: none;
  border-radius: 0.5rem;
  background: none;
  color: var(--text-primary);
  text-align: left;
}

button:hover {
  background: var(--bg-tertiary);
}

.all-title {
  font-size: 0.95rem;
  font-weight: 600;
}

.all-text {
  color: var(--text-secondary);
  font-size: 0.85rem;
  line-height: 1.45;
}

.all-blocked {
  font-style: italic;
}
</style>
