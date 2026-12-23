<template>
  <SettingsSection id="server-library">
    <div v-if="state === 'failed'" class="settings-inline">
      <p class="settings-note" role="alert">Could not load the server library.</p>
      <button type="button" class="btn btn-secondary btn-sm" @click="load">Try again</button>
    </div>
    <SettingItem id="server-library" kind="field">
      <template #default="{ control }">
        <select v-bind="control" v-model="choice.name" :disabled="state !== 'ready'">
          <option :value="null">{{ state === 'loading' ? 'Loading...' : 'None' }}</option>
          <option v-for="name in names" :key="name" :value="name">{{ name }}</option>
        </select>
      </template>
      <template v-if="preview || leaving" #after>
        <p v-if="preview?.state === 'loading'" class="settings-note" role="status">Counting the posts in {{ choice.name }}'s library...</p>
        <div v-else-if="preview?.state === 'failed'" class="settings-inline">
          <p class="settings-note" role="alert">Could not count the posts that would become visible.</p>
          <button type="button" class="btn btn-secondary btn-sm" @click="loadPreview">Try again</button>
        </div>
        <p v-else-if="preview" class="settings-warning" role="status">
          <strong>{{ becomesVisible }}</strong>
          <template v-if="preview.posts">
            {{ ' ' }}{{ choice.name === authStore.user?.username ? 'This is your own library.' : 'Ask its owner first.' }}
            An account made just for this is safer. You can add one on the Users page.
          </template>
        </p>
        <p v-if="leaving" class="settings-note">
          {{ savedName }}'s library is private again after you save, also for people who added to it.
        </p>
      </template>
    </SettingItem>
    <SettingItem id="everyone-shares">
      <template #default="{ control }">
        <input v-bind="control" v-model="choice.everyoneShares" type="checkbox" :disabled="state !== 'ready' || !sharingIsOn || !choice.name" />
      </template>
      <!-- Until the phone app shows what its account added there (docs/shared-boorus-plan.md 4.5). -->
      <template v-if="state === 'ready'" #after>
        <p v-if="!sharingIsOn" class="settings-note">
          This cannot be turned on for now. The phone app does not show the server library yet, so a picture sent from a phone would seem to have vanished.
        </p>
        <p v-else class="settings-warning">
          The phone app does not show the server library yet: a picture sent from a phone gets here, but seems to have vanished on the phone.
          You can turn this off. After that it cannot be turned on again for now.
        </p>
      </template>
    </SettingItem>
    <SettingItem id="remove-metadata" v-slot="{ control }">
      <input v-bind="control" v-model="choice.removeMetadata" type="checkbox" :disabled="state !== 'ready'" />
    </SettingItem>
    <SettingsSaveRow label="Save server library" :busy="saving" :dirty="dirty" :disabled="!canSave" :status="status" @save="save" />
  </SettingsSection>
</template>

<script setup>
import { computed, onMounted } from 'vue'
import { useAuthStore } from '../account'
import { SettingItem, SettingsSaveRow, SettingsSection } from './parts'
import { useSettingsServerLibrary } from './useSettingsServerLibrary.js'

const authStore = useAuthStore()
const { state, names, choice, savedName, sharingIsOn, dirty, saving, status, preview, canSave, load, loadPreview, save } = useSettingsServerLibrary()

const leaving = computed(() => savedName.value && choice.name !== savedName.value)
const becomesVisible = computed(() => {
  const count = preview.value?.posts
  if (!count) return `${choice.name}'s library has no posts yet. What is added to it will be visible to every account.`
  return `${count} post${count === 1 ? '' : 's'} in ${choice.name}'s library will become visible to every account.`
})

onMounted(load)
</script>
