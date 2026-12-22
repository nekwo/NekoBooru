<template>
  <div class="tag-sidebar">
    <div v-for="group in groups" :key="group.category" class="tag-group">
      <h4 class="tag-group-heading" :style="{ color: group.color }">{{ group.label }}</h4>
      <ul class="tag-rows">
        <li v-for="tag in group.tags" :key="tag.name" class="tag-row">
          <router-link
            class="tag-wiki"
            :to="{ path: '/tags', query: { q: tag.name } }"
            :title="`Show ${tagLabel(tag)} in the tag list`"
          >?</router-link>
          <TagSearchMenu
            class="tag-name-menu"
            trigger-class="tag-name"
            :tag="tag.name"
            :label="tagLabel(tag)"
            :display-name="tagLabel(tag)"
            :sankaku-name="tag.sankakuName || ''"
            :e621-name="tag.e621Name || ''"
            :title="tag.name"
            :color="group.color"
            :library="library"
          />
          <span v-if="tag.usageCount" class="tag-count">{{ formatCount(tag.usageCount) }}</span>
        </li>
      </ul>
    </div>
    <p v-if="!groups.length" class="tag-empty">No tags yet.</p>
  </div>
</template>

<script setup>
import { computed } from 'vue'
import { groupTags, tagLabel } from './tagGroups.js'
import TagSearchMenu from './TagSearchMenu.vue'

const props = defineProps({
  // [{ name, category, categoryColor, usageCount, sankakuName, e621Name }] - post.tagDetails
  tags: {
    type: Array,
    default: () => [],
  },
  // The library a search from here stays in (see TagSearchMenu).
  library: {
    type: String,
    default: '',
  },
})

const groups = computed(() => groupTags(props.tags))

function formatCount(count) {
  const value = Number(count) || 0
  if (value >= 1000000) return `${(value / 1000000).toFixed(1).replace(/\.0$/, '')}M`
  if (value >= 10000) return `${Math.round(value / 1000)}k`
  return String(value)
}
</script>

<style scoped>
.tag-sidebar {
  font-size: 0.85rem;
  line-height: 1.5;
}

.tag-group + .tag-group {
  margin-top: 0.85rem;
}

.tag-group-heading {
  margin: 0 0 0.2rem;
  font-size: 0.85rem;
  font-weight: 700;
}

.tag-rows {
  list-style: none;
  margin: 0;
  padding: 0;
}

.tag-row {
  display: flex;
  align-items: baseline;
  gap: 0.35rem;
}

.tag-wiki {
  flex: none;
  color: var(--text-secondary);
  text-decoration: none;
  font-size: 0.8rem;
}

.tag-wiki:hover {
  text-decoration: underline;
}

.tag-name-menu {
  min-width: 0;
}

.tag-count {
  margin-left: auto;
  flex: none;
  color: var(--text-secondary);
  font-size: 0.78rem;
  font-variant-numeric: tabular-nums;
}

.tag-empty {
  color: var(--text-secondary);
  margin: 0;
}
</style>
