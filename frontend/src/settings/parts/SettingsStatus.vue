<template>
  <p
    v-if="status?.show"
    class="settings-status"
    :class="status.success ? 'success' : 'error'"
    :role="status.success ? 'status' : 'alert'"
  >
    <span aria-hidden="true">{{ status.success ? '✓' : '✗' }}</span>
    {{ status.message }}
  </p>
</template>

<script setup>
defineProps({
  // { show, success, message }, as the settings composables keep it.
  status: { type: Object, default: null },
})
</script>

<style scoped>
.settings-status {
  display: flex;
  gap: 0.4rem;
  font-size: 0.88rem;
  overflow-wrap: anywhere;
}

.success {
  color: var(--settings-ok);
}

.error {
  color: var(--settings-bad);
}
</style>
