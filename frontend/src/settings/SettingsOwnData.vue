<template>
  <SettingsSection id="own-data">
    <SettingItem id="storage-used" kind="group">
      <p v-if="storageState === 'loading'" class="settings-note" role="status">Loading...</p>
      <div v-else-if="storageState === 'failed'" class="settings-inline">
        <p class="settings-note" role="alert">Could not load this.</p>
        <button type="button" class="btn btn-secondary btn-sm" @click="loadStorage">Try again</button>
      </div>
      <template v-else>
        <p>
          <strong>{{ formatBytes(storage.used) }}</strong>
          {{ storage.limit == null ? 'used. Your account has no limit.' : `of ${formatBytes(storage.limit)} used.` }}
        </p>
        <div v-if="storage.limit != null" class="settings-progress">
          <progress max="100" :value="full ? 100 : share" aria-label="Space used"></progress>
        </div>
        <p v-if="full" class="settings-warning">Your space is full, so you cannot add anything. Delete something and then remove your deleted posts for good, or ask an admin for more.</p>
      </template>
    </SettingItem>

    <SettingItem v-if="leftOver" id="left-over-uploads" kind="group" :status="clearStatus">
      <p v-if="!leftOver.count" class="settings-note">There are none.</p>
      <div v-else class="settings-inline">
        <span>{{ leftOver.count }} {{ leftOver.count === 1 ? 'upload takes' : 'uploads take' }} <strong>{{ formatBytes(leftOver.bytes) }}</strong>.</span>
        <button type="button" class="btn btn-danger btn-sm" :disabled="clearing" @click="deleteLeftOver">{{ clearing ? 'Deleting...' : 'Delete them...' }}</button>
      </div>
    </SettingItem>

    <SettingItem v-if="storage?.deleted !== undefined" id="own-deleted-posts" kind="group" :status="removeStatus">
      <p v-if="!storage.deleted" class="settings-note">They take no space.</p>
      <div v-else class="settings-inline">
        <span>They take <strong>{{ formatBytes(storage.deleted) }}</strong>.</span>
        <button type="button" class="btn btn-danger btn-sm" :disabled="removing" @click="removeDeleted">{{ removing ? 'Removing...' : 'Remove them for good...' }}</button>
      </div>
    </SettingItem>

    <SettingItem id="export-library" kind="group">
      <a class="btn btn-secondary" :href="api.exportLibraryUrl" download>Download my library</a>
    </SettingItem>

    <SettingItem id="delete-account" kind="group" :status="deleteStatus">
      <button v-if="!leaving" type="button" class="btn btn-danger" @click="askToLeave(true)">Delete my account...</button>
      <form v-else class="leave-form" @submit.prevent="deleteAccount">
        <p><strong>This cannot be undone.</strong></p>
        <dl class="settings-facts">
          <div><dt>Goes</dt><dd>Your posts and their files, tags, pools, notes, comments, favourites, access tokens and your sharing with others.</dd></div>
          <div><dt>Stays</dt><dd>What you added to the server library, and copies other people made of your posts.</dd></div>
        </dl>
        <p class="settings-note">Download your library first if you want to keep it.</p>
        <input type="text" autocomplete="username" :value="authStore.user?.username" readonly hidden />
        <label for="leave-password">Your password</label>
        <input id="leave-password" v-model="password" type="password" autocomplete="current-password" />
        <div class="settings-inline">
          <button type="submit" class="btn btn-danger" :disabled="!password || deleting">
            {{ deleting ? 'Deleting...' : 'Delete my account and library' }}
          </button>
          <button type="button" class="btn btn-secondary" :disabled="deleting" @click="askToLeave(false)">Cancel</button>
        </div>
      </form>
    </SettingItem>
  </SettingsSection>
</template>

<script setup>
import { onMounted } from 'vue'
import { useRouter } from 'vue-router'
import { api } from '../api'
import { useAuthStore } from '../account'
import { formatBytes } from '../ui'
import { SettingItem, SettingsSection } from './parts'
import { useSettingsOwnData } from './useSettingsOwnData.js'

const authStore = useAuthStore()
const router = useRouter()
const {
  storage,
  storageState,
  share,
  full,
  loadStorage,
  removing,
  removeStatus,
  removeDeleted,
  leftOver,
  clearing,
  clearStatus,
  deleteLeftOver,
  leaving,
  password,
  deleting,
  deleteStatus,
  askToLeave,
  deleteAccount,
} = useSettingsOwnData({ onLeft: () => router.push({ name: 'login' }) })

onMounted(loadStorage)
</script>

<style scoped>
.leave-form {
  display: grid;
  gap: 0.75rem;
  max-width: 34rem;
}

.leave-form label {
  margin-bottom: -0.4rem;
}
</style>
