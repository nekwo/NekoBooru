<template>
  <BatchCard
    title="Organize & Cleanup"
    :description="canMove ? 'Pool selected posts, move them to the server library, or remove bad imports.' : 'Pool selected posts or remove bad imports.'"
    :open="false"
  >
    <div class="batch-actions-row">
      <button type="button" class="btn btn-secondary" :disabled="!selectedCount || busy" @click="$emit('add-to-pool')">
        Add to pool
      </button>
      <button v-if="canMove" type="button" class="btn btn-secondary" :disabled="!selectedCount || busy" @click="$emit('move')">
        Move to server library
      </button>
      <button type="button" class="btn btn-danger" :disabled="!selectedCount || busy" @click="$emit('delete')">
        Delete selected
      </button>
    </div>
  </BatchCard>
</template>

<script setup>
import BatchCard from './BatchCard.vue'

defineProps({
  // Whether this account may add to the server library.
  canMove: {
    type: Boolean,
    default: false,
  },
  selectedCount: {
    type: Number,
    default: 0,
  },
  busy: {
    type: Boolean,
    default: false,
  },
})

defineEmits(['add-to-pool', 'move', 'delete'])
</script>

<style scoped src="./batchForms.css"></style>
