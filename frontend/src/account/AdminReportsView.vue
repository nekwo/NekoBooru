<template>
  <section>
    <h2>Reports</h2>
    <p class="note">Posts that someone who can see them says should not be here. Only admins see this page.</p>
    <p v-if="done" class="done" role="status">{{ done }}</p>

    <p v-if="state === 'loading'" class="note" role="status">Loading…</p>
    <div v-else-if="state === 'failed'" class="row">
      <p class="problem" role="alert">The reports could not be loaded.</p>
      <button type="button" class="btn btn-secondary btn-sm" @click="load">Try again</button>
    </div>
    <p v-else-if="!reports.length" class="note">No open reports.</p>
    <ul v-else class="reports">
      <li v-for="report in reports" :key="report.id" class="report card">
        <AdminReportPicture :report="report" />
        <div class="about">
          <p class="reason">{{ report.reason || 'No reason given.' }}</p>
          <p class="note">
            In the library of <strong>{{ report.owner }}</strong>.
            Reported by <strong>{{ report.reportedBy || 'a deleted account' }}</strong> on {{ serverTime(report.at).toLocaleDateString() }}.
          </p>
          <div class="row">
            <button type="button" class="btn btn-secondary btn-sm" @click="ask(report, 'dismiss')">Dismiss</button>
            <button type="button" class="btn btn-danger btn-sm" @click="ask(report, 'remove')">Remove</button>
            <button type="button" class="btn btn-danger btn-sm" @click="ask(report, 'block')">Remove and block</button>
          </div>
        </div>
      </li>
    </ul>

    <AdminDialog
      v-if="asked"
      :title="QUESTIONS[asked.what].title"
      :action="QUESTIONS[asked.what].action"
      :danger="asked.what !== 'dismiss'"
      :busy="busy"
      :error="error"
      @close="asked = null"
      @confirm="decide"
    >
      <p>{{ QUESTIONS[asked.what].text(asked.report) }}</p>
      <label v-if="asked.what === 'block'" class="check">
        <input v-model="everywhere" type="checkbox" />
        <span>Also take it out of every other library<small>Without this, others who have the same file keep it.</small></span>
      </label>
    </AdminDialog>
  </section>
</template>

<script setup>
import { ref } from 'vue'
import { serverTime } from '../ui'
import AdminDialog from './AdminDialog.vue'
import AdminReportPicture from './AdminReportPicture.vue'
import { useAdminReports } from './useAdminReports.js'

const QUESTIONS = {
  dismiss: {
    title: 'Dismiss this report?',
    action: 'Dismiss',
    text: () => 'The post stays as it is, and the report is closed.',
  },
  remove: {
    title: 'Remove this post?',
    action: 'Remove',
    text: ({ owner }) => `It is taken out of the library of ${owner}. The same file can be added again.`,
  },
  block: {
    title: 'Remove and block this post?',
    action: 'Remove and block',
    text: ({ owner }) => `It is taken out of the library of ${owner}, and nobody can add the same file here again. You can unblock it under Blocked files.`,
  },
}

const { reports, state, done, load, dismiss, remove } = useAdminReports()

const asked = ref(null)
const everywhere = ref(false)
const busy = ref(false)
const error = ref('')

function ask(report, what) {
  asked.value = { report, what }
  everywhere.value = false
  error.value = ''
}

async function decide() {
  const { report, what } = asked.value
  busy.value = true
  error.value = ''
  try {
    if (what === 'dismiss') await dismiss(report)
    else await remove(report, { block: what === 'block', everywhere: everywhere.value })
    asked.value = null
  } catch (err) {
    error.value = err.message || 'That did not work.'
  } finally {
    busy.value = false
  }
}
</script>

<style scoped src="./admin.css"></style>

<style scoped>
.reports {
  display: grid;
  gap: 1rem;
  margin-top: 1rem;
  list-style: none;
}

.report {
  display: grid;
  grid-template-columns: 14rem minmax(0, 1fr);
  gap: 1.25rem;
}

.about {
  display: grid;
  align-content: start;
  gap: 0.75rem;
}

.reason {
  white-space: pre-wrap;
  overflow-wrap: anywhere;
}

.done {
  margin-top: 0.75rem;
}

@media (max-width: 600px) {
  .report {
    grid-template-columns: minmax(0, 1fr);
  }
}
</style>
