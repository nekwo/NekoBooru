<template>
  <SettingsSection id="publishing">
    <SettingsSwitch id="publishing-allowed" :how="PUBLISHING" />
    <SettingsSwitch id="invites-allowed" :how="INVITES" />
    <SettingsServerMoved v-if="!findSetting('server-moved').frozen" id="server-moved" />
  </SettingsSection>
</template>

<script setup>
import { publishingApi } from '../api'
import { SettingsSection, findSetting } from './parts'
import SettingsServerMoved from './SettingsServerMoved.vue'
import SettingsSwitch from './SettingsSwitch.vue'

// What accounts here may show to people without an account on this server.
const isOn = ({ enabled }) => enabled === true
const PUBLISHING = {
  read: async () => isOn(await publishingApi.getSwitch()),
  write: async (wanted) => isOn(await publishingApi.setSwitch(wanted)),
  question: 'Close every public booru on this server? Their addresses stop working at once. Their settings are kept.',
  done: (on) => (on ? 'Accounts may publish now.' : 'Every public booru here is closed.'),
}
const INVITES = {
  read: async () => isOn(await publishingApi.getInvitesSwitch()),
  write: async (wanted) => isOn(await publishingApi.setInvitesSwitch(wanted)),
  question: 'Stop every invite on this server? Whoever was invited sees nothing any more, until you turn this on again.',
  done: (on) => (on ? 'Accounts may invite people now.' : 'No invite works any more.'),
}
</script>
