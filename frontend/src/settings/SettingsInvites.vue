<template>
  <SettingsSection :id="`${library}-invites`">
    <p v-if="state === 'no library'" class="settings-note">There is no server library. Choose one under Server first.</p>
    <template v-else>
      <SettingItem :id="`${library}-invite-new`" kind="group" :status="status">
        <div v-if="fresh" class="settings-callout fresh" role="status">
          <p><strong>Copy this link now{{ fresh.label ? ` and send it to ${fresh.label}` : '' }}.</strong> It is not shown again, and it works once.</p>
          <CopyField :value="fresh.link" label="The invite link">
            <button type="button" class="btn btn-secondary" @click="fresh = null">Done</button>
          </CopyField>
        </div>
        <form class="settings-inline" @submit.prevent="create">
          <label class="wide">Who it is for<input v-model.trim="label" type="text" maxlength="64" placeholder="Kim" /></label>
          <label>Days to use the link<input v-model="days" type="number" min="1" max="365" step="1" required /></label>
          <button type="submit" class="btn" :disabled="busy">Make an invite link</button>
        </form>
      </SettingItem>
      <SettingItem :id="`${library}-invite-list`" kind="group">
        <p v-if="state === 'loading'" class="settings-note" role="status">Loading...</p>
        <div v-else-if="state === 'failed'" class="settings-inline">
          <p class="settings-note" role="alert">Could not load the invites.</p>
          <button type="button" class="btn btn-secondary btn-sm" @click="load">Try again</button>
        </div>
        <p v-else-if="!invites.length" class="settings-note">Nobody is invited.</p>
        <ul v-else class="settings-entries">
          <li v-for="invite in invites" :key="invite.id">
            <span><strong>{{ invite.label || 'Without a name' }}</strong><small>{{ inWords(invite) }}</small></span>
            <button type="button" class="btn btn-secondary btn-sm" :disabled="busy" :aria-label="`Take back the invite for ${invite.label || 'somebody without a name'}`" @click="takeBack(invite)">Take back</button>
          </li>
        </ul>
      </SettingItem>
    </template>
  </SettingsSection>
</template>

<script setup>
import { onMounted, ref } from 'vue'
import { CopyField, serverTime } from '../ui'
import { SettingItem, SettingsSection } from './parts'
import { useSettingsInvites } from './useSettingsInvites.js'

const props = defineProps({
  // Whose posts an invite shows: 'mine', or 'server' for the server library's.
  library: { type: String, required: true },
})

const { state, invites, busy, status, fresh, load, make, takeBack } = useSettingsInvites(props.library)
onMounted(load)

const label = ref('')
const days = ref(7)
async function create() {
  if (await make({ label: label.value, days: Number(days.value) })) label.value = ''
}

const day = (time) => serverTime(time).toLocaleDateString(undefined, { dateStyle: 'medium' })

function inWords({ redeemedAt, lastUsedAt, expiresAt }) {
  if (redeemedAt) return `Added on ${day(redeemedAt)}, ${lastUsedAt ? `last looked at on ${day(lastUsedAt)}` : 'not looked at yet'}`
  if (expiresAt && serverTime(expiresAt) < new Date()) return `Ended on ${day(expiresAt)}, nobody used it`
  return `Not used yet${expiresAt ? `, the link works until ${day(expiresAt)}` : ''}`
}
</script>

<style scoped>
.fresh {
  margin-bottom: 1rem;
}

form {
  align-items: end;
}

form label {
  display: grid;
  gap: 0.25rem;
  font-size: 0.88rem;
}

form .wide {
  flex: 1 1 12rem;
}

form input {
  width: 100%;
}
</style>
