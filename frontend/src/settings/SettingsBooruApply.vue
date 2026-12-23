<template>
  <SettingItem :id="id" kind="group" :status="status">
    <form @submit.prevent="apply">
      <label>Address of the other server<input v-model.trim="server" type="text" inputmode="url" placeholder="https://neko.example.org" autocapitalize="off" autocomplete="off" spellcheck="false" /></label>
      <label>A word to its admin<textarea v-model.trim="note" rows="2" maxlength="500"></textarea></label>
      <button type="submit" class="btn btn-secondary" :disabled="!open || !server || sending">{{ sending ? 'Sending...' : 'Ask to be listed' }}</button>
      <p v-if="!open" class="settings-note">Open your public booru first.</p>
    </form>
  </SettingItem>
</template>

<script setup>
import { ref } from 'vue'
import { publishingApi } from '../api'
import { SettingItem } from './parts'

// Asking another server's admin to put this public booru on their list.
const props = defineProps({
  id: { type: String, required: true },
  library: { type: String, required: true },
  // Whether there is something to look at yet.
  open: { type: Boolean, required: true },
})

const server = ref('')
const note = ref('')
const sending = ref(false)
const status = ref(null)

async function apply() {
  sending.value = true
  status.value = null
  try {
    await publishingApi.applyToList({ server: server.value, note: note.value, library: props.library })
    status.value = { show: true, success: true, message: `Sent. An admin of ${server.value} looks at your booru and decides. You get no answer here.` }
    server.value = ''
    note.value = ''
  } catch (error) {
    status.value = { show: true, success: false, message: `It was not sent: ${error.message}` }
  } finally {
    sending.value = false
  }
}
</script>

<style scoped>
form,
label {
  display: grid;
  gap: 0.75rem;
  justify-items: start;
}

form {
  width: min(100%, 34rem);
}

label {
  gap: 0.25rem;
  width: 100%;
  font-size: 0.88rem;
}

label > * {
  width: 100%;
}
</style>
