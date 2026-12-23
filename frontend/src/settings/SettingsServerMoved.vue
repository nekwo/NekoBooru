<template>
  <SettingItem :id="id" kind="group" :status="status">
    <p v-if="moved?.from" class="settings-note">
      This server says that it moved from <strong>{{ moved.from }}</strong> to <strong>{{ moved.address }}</strong>.
    </p>
    <form class="settings-inline" @submit.prevent="say(before)">
      <label>Its old address<input v-model.trim="before" type="text" inputmode="url" placeholder="https://old.example.org" autocapitalize="off" autocomplete="off" spellcheck="false" /></label>
      <button type="submit" class="btn btn-secondary btn-sm" :disabled="!before || busy">{{ busy ? 'Telling...' : 'Say that it moved' }}</button>
      <button v-if="moved?.from" type="button" class="btn btn-secondary btn-sm" :disabled="busy" @click="say(null)">Take it back</button>
    </form>
    <p class="settings-note">Its new address is the one you have open now: <strong>{{ here }}</strong></p>
  </SettingItem>
</template>

<script setup>
import { onMounted, ref } from 'vue'
import { publishingApi } from '../api'
import { SettingItem } from './parts'

defineProps({ id: { type: String, required: true } })

const here = window.location.origin
const moved = ref(null) // { from, address }
const before = ref('')
const busy = ref(false)
const status = ref(null)

onMounted(async () => {
  try {
    moved.value = await publishingApi.getMoved()
    before.value = moved.value.from || ''
  } catch (error) {
    status.value = { show: true, success: false, message: `Could not load whether this server moved: ${error.message}` }
  }
})

function whatHappened({ told, notTold }) {
  const lists = (count) => `${count} ${count === 1 ? 'list' : 'lists'}`
  if (!told.length && !notTold.length) return 'Saved. No other server’s list had to be told.'
  if (!notTold.length) return `Saved, and ${lists(told.length)} told.`
  return `Saved, and ${lists(told.length)} told. These did not take it: ${notTold.join(', ')}. Try again later, or ask to be listed there again.`
}

async function say(from) {
  busy.value = true
  status.value = null
  try {
    const answer = await publishingApi.sayItMoved(from)
    moved.value = answer
    if (!from) before.value = ''
    status.value = { show: true, success: !answer.notTold.length, message: from ? whatHappened(answer) : 'Taken back. Lists that were told keep the new address.' }
  } catch (error) {
    status.value = { show: true, success: false, message: `This was not saved: ${error.message}` }
  } finally {
    busy.value = false
  }
}
</script>

<style scoped>
/* The buttons stand beside the field, not beside its name. */
form {
  align-items: flex-end;
}

label {
  display: grid;
  flex: 1 1 14rem;
  gap: 0.3rem;
  font-size: 0.85rem;
}
</style>
