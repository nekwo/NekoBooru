<template>
  <SettingsSection id="ai-library">
    <p v-if="!autoTagSettings.enabled" class="settings-note">
      {{ isAdmin ? 'Turn on AI features first.' : 'An admin has not turned on AI features for this server.' }}
    </p>
    <p v-else-if="!mayDo('useAi')" class="settings-note">AI tagging is not switched on for your account. An admin can allow it.</p>
    <SettingItem v-else id="ai-bulk" kind="group" :status="bulkStatus" v-slot="{ control }">
      <label class="settings-sublabel" :for="control.id">Which posts</label>
      <div class="settings-inline">
        <select v-bind="control" v-model="autoTagMode">
          <option value="lightly_tagged">Posts with few tags</option>
          <option value="untagged">Posts without tags</option>
          <option value="videos">All videos</option>
          <option value="images">All images</option>
          <option value="all">All posts</option>
          <option value="everything">All posts, with every downloaded model</option>
        </select>
        <button type="button" class="btn btn-secondary" @click="estimateAutoTags">Count posts</button>
      </div>
      <p class="settings-note">{{ bulkPipelineSummary }}</p>
      <p v-if="autoTagEstimate" class="bulk-estimate" role="status">
        <strong>{{ autoTagEstimate.total }} posts match:</strong>
        {{ autoTagEstimate.images }} images, {{ autoTagEstimate.gifs }} GIFs and {{ autoTagEstimate.videos }} videos.
        <template v-if="autoTagEstimate.models">
          Models: {{ autoTagEstimate.models.length ? autoTagEstimate.models.join(', ') : 'none can run here' }}.
        </template>
      </p>

      <div v-if="autoTagJob" class="settings-progress">
        <p>
          <strong>{{ jobTitle }}</strong>
          {{ autoTagJob.processed }} of {{ autoTagJob.total }} posts done. Tagged {{ autoTagJob.tagged || 0 }},
          skipped {{ autoTagJob.skipped || 0 }}, failed {{ autoTagJob.failed || 0 }}.
        </p>
        <progress max="100" :value="autoTagProgressPercent" aria-label="Bulk tagging"></progress>
        <p v-if="autoTagJob.error" class="settings-state is-bad">{{ autoTagJob.error }}</p>
      </div>

      <div class="settings-inline">
        <button
          v-if="autoTagJobRunning"
          type="button"
          class="btn btn-danger"
          :disabled="autoTagJob.status === 'cancelling'"
          @click="cancelAutoTagJob"
        >
          {{ autoTagJob.status === 'cancelling' ? 'Stopping after this post...' : 'Cancel job' }}
        </button>
        <template v-else>
          <button type="button" class="btn" :class="{ 'btn-secondary': canApplyPreview }" @click="startAutoTagJob(true)">
            {{ canViewPreview ? 'Preview again' : 'Preview tags' }}
          </button>
          <button v-if="canViewPreview" type="button" class="btn btn-secondary" @click="viewPreviewedJob">Review suggestions</button>
          <button v-if="canApplyPreview" type="button" class="btn" @click="applyPreviewedJob">Apply suggestions</button>
          <button type="button" class="btn btn-danger" @click="startAutoTagJob(false)">Tag without preview</button>
        </template>
      </div>
      <p v-if="isAdmin && autoTagDirty" class="settings-note">Starting a job also saves your changed AI settings.</p>
    </SettingItem>
  </SettingsSection>
</template>

<script setup>
import { computed } from 'vue'
import { mayDo } from '../../account'
import { SettingItem, SettingsSection } from '../parts'

const props = defineProps({
  // The object returned by useSettingsBulkJob().
  bulk: {
    type: Object,
    required: true,
  },
  // The object returned by useSettingsAutoTag().
  autoTag: {
    type: Object,
    required: true,
  },
})

const {
  isAdmin,
  autoTagMode,
  autoTagEstimate,
  autoTagJob,
  bulkStatus,
  autoTagJobRunning,
  canViewPreview,
  canApplyPreview,
  autoTagProgressPercent,
  bulkPipelineSummary,
  estimateAutoTags,
  startAutoTagJob,
  cancelAutoTagJob,
  viewPreviewedJob,
  applyPreviewedJob,
} = props.bulk

const { autoTagSettings, autoTagDirty } = props.autoTag

const jobTitle = computed(() => {
  const what = autoTagJob.value?.dryRun ? 'Preview' : 'Tagging'
  return {
    queued: `${what} is waiting to start.`,
    running: `${what} is running.`,
    cancelling: `${what} is stopping.`,
    cancelled: `${what} was cancelled.`,
    completed: `${what} is finished.`,
    failed: `${what} failed.`,
  }[autoTagJob.value?.status] || `${what}: ${autoTagJob.value?.status}.`
})
</script>

<style scoped>
.bulk-estimate {
  color: var(--text-primary);
  font-size: 0.9rem;
}
</style>
