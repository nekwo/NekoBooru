<template>
  <div v-if="reporting" class="modal-overlay" @click.self="closeReport" @keydown.esc="closeReport">
    <form class="modal" role="dialog" aria-labelledby="report-title" @submit.prevent="sendReport">
      <h2 id="report-title">Report this post</h2>
      <p class="report-text">The admins of this server get your report, with your name.</p>
      <label for="report-reason">What is wrong with it?</label>
      <textarea id="report-reason" ref="reasonBox" v-model="reason" rows="4" maxlength="1000"></textarea>
      <p v-if="reportError" class="report-error" role="alert">{{ reportError }}</p>
      <div class="modal-actions">
        <button type="button" class="btn btn-secondary" @click="closeReport">Cancel</button>
        <button type="submit" class="btn" :disabled="sending || !reason.trim()">{{ sending ? 'Sending...' : 'Send report' }}</button>
      </div>
    </form>
  </div>
</template>

<script setup>
import { nextTick, ref, watch } from 'vue'

const props = defineProps({
  // The object returned by usePostReport().
  report: {
    type: Object,
    required: true,
  },
})

const { reporting, reason, sending, reportError, closeReport, sendReport } = props.report
const reasonBox = ref(null)
watch(reporting, async (open) => {
  if (!open) return
  await nextTick()
  reasonBox.value?.focus()
})
</script>

<style scoped>
.report-text {
  margin-bottom: 1rem;
  color: var(--text-secondary);
}

.modal label {
  display: block;
  margin-bottom: 0.35rem;
  color: var(--text-primary);
}

.modal textarea {
  width: 100%;
  resize: vertical;
}

.report-error {
  margin-top: 0.75rem;
  color: var(--coral);
}
</style>
<style scoped src="../ui/modal.css"></style>
