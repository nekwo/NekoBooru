<template>
  <SettingsSection id="hosting">
    <SettingsSwitch id="for-others" :how="FOR_OTHERS">
      <p v-if="authStore.forOthers && inUse.length" class="settings-note">
        In use now: {{ inUse.map((what) => IN_WORDS[what] || what).join(', ') }}. This can be turned off once none of it is.
      </p>
    </SettingsSwitch>
  </SettingsSection>
</template>

<script setup>
import { ref } from 'vue'
import { useAuthStore } from '../account'
import api from '../api'
import { SettingsSection } from './parts'
import SettingsSwitch from './SettingsSwitch.vue'

const authStore = useAuthStore()
// What of it this server uses.
const IN_WORDS = {
  accounts: 'more than one account',
  signUp: 'sign-up',
  terms: 'terms of use',
  serverLibrary: 'a server library',
  publishing: 'public boorus',
  invites: 'invites',
  booruList: 'a list of boorus',
  reports: 'an open report',
  storageLimits: 'a storage limit',
}
const inUse = ref([])
function isOn(hosting) {
  inUse.value = hosting.inUse || []
  return hosting.forOthers === true
}
const FOR_OTHERS = {
  read: async () => isOn(await api.getHosting()),
  write: async (wanted) => isOn(await api.setHosting(wanted)),
  done: (on) => (on ? 'The settings for other people are here now.' : 'The settings for other people are hidden.'),
}
</script>
