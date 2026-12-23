<template>
  <SettingsSection id="sharing">
    <SettingItem id="signed-in" kind="group">
      <p class="account-line">
        <strong>{{ authStore.user?.username }}</strong>
        ({{ authStore.isAdmin ? 'admin' : 'regular account' }})
        <router-link v-if="authStore.isAdmin" to="/admin/users">Manage users</router-link>
      </p>
    </SettingItem>

    <SettingsPassword :account="account" />

    <SettingItem id="share-library" kind="group">
      <p v-if="accountState !== 'ready'" class="settings-note">{{ notLoaded }}</p>
      <p v-else-if="!directoryUsernames.length" class="settings-note">
        There are no other accounts yet. {{ authStore.isAdmin ? 'Add one on the Users page.' : 'Ask an admin to add one.' }}
      </p>
      <template v-else>
        <div class="share-list">
          <label v-for="name in directoryUsernames" :key="name">
            <input type="checkbox" :value="name" v-model="shareSelection" />
            {{ name }}{{ answerOf(name) }}
          </label>
        </div>
        <SettingsSaveRow
          label="Save sharing"
          :busy="sharesSaving"
          :dirty="sharesDirty"
          :status="sharesStatus"
          @save="saveShares"
        />
      </template>
    </SettingItem>

    <SettingItem id="shared-with-me" kind="group" :status="declineStatus">
      <p v-if="accountState !== 'ready'" class="settings-note">{{ notLoaded }}</p>
      <p v-else-if="!sharedLibraries.length && !offeredToMe.length" class="account-line">Nobody shares a library with you yet.</p>
      <ul v-else class="token-list">
        <li v-for="name in offeredToMe" :key="name">
          <span>{{ name }} wants to share with you</span>
          <span class="settings-inline">
            <button type="button" class="btn btn-sm" :aria-label="`Accept ${name}'s library`" :disabled="declining" @click="setDeclined(name, false)">Accept</button>
            <button type="button" class="btn btn-secondary btn-sm" :aria-label="`Decline ${name}'s library`" :disabled="declining" @click="setDeclined(name, true)">Decline</button>
          </span>
        </li>
        <li v-for="{ name, note, declined } in sharedLibraries" :key="name">
          <span>{{ name }}{{ note }}</span>
          <button
            v-if="declined !== null"
            type="button"
            class="btn btn-secondary btn-sm"
            :aria-label="declined ? `Show ${name}'s library again` : `Decline ${name}'s library`"
            :disabled="declining"
            @click="setDeclined(name, !declined)"
          >{{ declined ? 'Show again' : 'Decline' }}</button>
        </li>
      </ul>
    </SettingItem>
  </SettingsSection>

  <SettingsSection id="api-tokens">
    <SettingItem id="api-tokens" kind="group" :status="tokenStatus" v-slot="{ control }">
      <div v-if="newRawToken" class="settings-callout">
        <label for="new-api-token"><strong>Copy this token now.</strong> It is not shown again.</label>
        <div class="settings-inline">
          <input id="new-api-token" :value="newRawToken" readonly @focus="$event.target.select()" />
          <button type="button" class="btn btn-secondary" @click="newRawToken = ''">I copied it</button>
        </div>
      </div>
      <ul v-if="apiTokens.length" class="token-list">
        <li v-for="token in apiTokens" :key="token.id">
          <span>
            <strong>{{ token.label }}</strong>
            <small>
              Created {{ formatDate(token.createdAt) }},
              {{ token.lastUsedAt ? `last used ${formatDate(token.lastUsedAt)}` : 'never used' }}
            </small>
          </span>
          <button
            type="button"
            class="btn btn-danger btn-sm"
            :aria-label="`Revoke ${token.label}`"
            @click="revokeToken(token)"
          >Revoke</button>
        </li>
      </ul>
      <label class="settings-sublabel" :for="control.id">Name for a new token</label>
      <div class="settings-inline">
        <input v-bind="control" v-model="newTokenLabel" type="text" placeholder="Browser extension" @keydown.enter.prevent="createToken" />
        <button type="button" class="btn btn-secondary" :disabled="tokenCreating || !newTokenLabel.trim()" @click="createToken">
          {{ tokenCreating ? 'Creating...' : 'Create token' }}
        </button>
      </div>
    </SettingItem>
  </SettingsSection>
</template>

<script setup>
import { computed } from 'vue'
import { SettingItem, SettingsSaveRow, SettingsSection } from './parts'
import SettingsPassword from './SettingsPassword.vue'
import { useAuthStore } from '../account'

const props = defineProps({
  // The object returned by useSettingsAccount().
  account: {
    type: Object,
    required: true,
  },
})

const authStore = useAuthStore()

const {
  accountState,
  directoryUsernames,
  shareSelection,
  sharedWithMe,
  offeredToMe,
  waitingForOthers,
  declinedByMe,
  declinedByOthers,
  declining,
  declineStatus,
  setDeclined,
  sharesSaving,
  sharesDirty,
  sharesStatus,
  tokenStatus,
  apiTokens,
  newTokenLabel,
  newRawToken,
  tokenCreating,
  saveShares,
  createToken,
  revokeToken,
  formatDate,
} = props.account

function answerOf(name) {
  if (declinedByOthers.value.includes(name)) return ' (declined)'
  return waitingForOthers.value.includes(name) ? ' (has not answered yet)' : ''
}

// Everyone sees the server library, so that one cannot be declined.
const sharedLibraries = computed(() => [
  ...sharedWithMe.value.map((name) => (
    name === authStore.user?.serverLibrary?.name
      ? { name, note: ' (server library)', declined: null }
      : { name, note: '', declined: false }
  )),
  ...declinedByMe.value.filter((name) => !sharedWithMe.value.includes(name))
    .map((name) => ({ name, note: ' (declined)', declined: true })),
])
const notLoaded = computed(() => (accountState.value === 'failed' ? 'Could not load this. Reload the page to try again.' : 'Loading...'))
</script>

<style scoped>
.account-line {
  color: var(--text-primary);
  overflow-wrap: anywhere;
}

.account-line a {
  margin-left: 0.5rem;
}

.share-list {
  display: flex;
  flex-wrap: wrap;
  gap: 0.5rem 1.5rem;
}

.share-list label {
  display: flex;
  align-items: center;
  gap: 0.5rem;
  min-height: 2rem;
}

.token-list {
  margin-bottom: 1rem;
  list-style: none;
}

.token-list li {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 1rem;
  padding: 0.5rem 0;
}

.token-list strong,
.token-list small {
  display: block;
  overflow-wrap: anywhere;
}

.token-list small {
  color: var(--text-secondary);
}
</style>
