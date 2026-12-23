<template>
  <SettingsSection id="deleted-posts">
    <div v-if="state === 'failed'" class="settings-inline">
      <p class="settings-note" role="alert">Could not load this.</p>
      <button type="button" class="btn btn-secondary btn-sm" @click="load">Try again</button>
    </div>
    <SettingItem id="deleted-posts-removed">
      <template #default="{ control }">
        <input v-bind="control" v-model="removes" type="checkbox" :disabled="state !== 'ready'" />
      </template>
    </SettingItem>
    <SettingItem id="deleted-posts-days" kind="field">
      <template #default="{ control }">
        <input v-bind="control" v-model="days" type="number" min="1" :max="MOST_DAYS" step="1" :disabled="!removes" />
      </template>
      <template v-if="removes" #after>
        <p v-if="!valid" class="settings-note" role="alert">Enter 1 to {{ MOST_DAYS }} days.</p>
        <template v-else-if="removesMore">
          <div v-if="preview?.state === 'failed'" class="settings-inline">
            <p class="settings-note" role="alert">Could not count what this would remove.</p>
            <button type="button" class="btn btn-secondary btn-sm" @click="loadPreview">Try again</button>
          </div>
          <p v-else-if="preview?.state !== 'ready'" class="settings-note" role="status">Counting what this would remove...</p>
          <div v-else class="settings-warning" role="status">
            <p>
              <strong>{{ preview.posts ? `Now: ${counted(preview.posts)} would go, which frees ${formatBytes(preview.bytes)}.` : 'Now: nothing would go.' }}</strong>
              From then on: every deleted post, {{ inDays(wanted) }} after it was deleted.
            </p>
            <p>This is for every account here, and nobody can bring those posts back. A backup of the data folder is the only copy left.</p>
          </div>
        </template>
      </template>
    </SettingItem>
    <SettingsSaveRow label="Save deleted posts" :busy="saving" :dirty="dirty" :disabled="!canSave" :status="status" @save="save" />
  </SettingsSection>
</template>

<script setup>
import { onMounted } from 'vue'
import { formatBytes } from '../ui'
import { SettingItem, SettingsSaveRow, SettingsSection } from './parts'
import { counted, inDays, MOST_DAYS, useSettingsDeletedPosts } from './useSettingsDeletedPosts.js'

const { state, removes, days, wanted, valid, dirty, removesMore, canSave, saving, status, preview, load, loadPreview, save } = useSettingsDeletedPosts()
onMounted(load)
</script>
