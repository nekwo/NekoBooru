<template>
  <AdminDialog :title="`New password for ${user.username}`" action="Set password" :busy="busy" :disabled="password.length < authStore.minPasswordLength" :error="error" @close="$emit('close')" @confirm="save">
    <label class="field">
      New password
      <input v-model="password" type="password" autocomplete="new-password" />
      <small class="note">At least {{ authStore.minPasswordLength }} characters. It signs {{ user.username }} out everywhere.</small>
    </label>
  </AdminDialog>
</template>

<script setup>
import { ref } from 'vue'
import AdminDialog from './AdminDialog.vue'
import { useAuthStore } from './auth.js'

const props = defineProps({
  user: { type: Object, required: true },
  // The object returned by useAdminUsers().
  accounts: { type: Object, required: true },
})
const emit = defineEmits(['close', 'saved'])

const authStore = useAuthStore()
const password = ref('')
const busy = ref(false)
const error = ref('')

async function save() {
  busy.value = true
  error.value = ''
  try {
    await props.accounts.change(props.user, { password: password.value })
    emit('saved')
    emit('close')
  } catch (err) {
    error.value = err.message || 'The password could not be set.'
  } finally {
    busy.value = false
  }
}
</script>

<style scoped src="./admin.css"></style>
