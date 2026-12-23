<template>
  <SettingsSection id="publishing">
    <SettingsSwitch id="publishing-allowed" :how="PUBLISHING" />
  </SettingsSection>
</template>

<script setup>
import { publishingApi } from '../api'
import { SettingsSection } from './parts'
import SettingsSwitch from './SettingsSwitch.vue'

// What accounts here may show to people without an account on this server.
const isOn = ({ enabled }) => enabled === true
const PUBLISHING = {
  read: async () => isOn(await publishingApi.getSwitch()),
  write: async (wanted) => isOn(await publishingApi.setSwitch(wanted)),
  question: 'Close every public booru on this server? Their addresses stop working at once. Their settings are kept.',
  done: (on) => (on ? 'Accounts may publish now.' : 'Every public booru here is closed.'),
}
</script>
