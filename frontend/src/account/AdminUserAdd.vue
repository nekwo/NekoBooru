<template>
  <AdminDialog title="Add user" action="Add" :busy="busy" :disabled="!ready" :error="error" @close="$emit('close')" @confirm="add">
    <label class="field">
      Username
      <input v-model.trim="username" autocomplete="off" />
    </label>
    <label class="field">
      Password
      <input v-model="password" type="password" autocomplete="new-password" />
      <small class="note">At least {{ authStore.minPasswordLength }} characters.</small>
    </label>
    <label class="check">
      <input v-model="isAdmin" type="checkbox" />
      <span>Admin<small>Can change every setting and account here.</small></span>
    </label>
  </AdminDialog>
</template>

<script setup>
import { computed, ref } from 'vue'
import AdminDialog from './AdminDialog.vue'
import { useAuthStore } from './auth.js'

const props = defineProps({
  // The object returned by useAdminUsers().
  accounts: { type: Object, required: true },
})
const emit = defineEmits(['close'])

const authStore = useAuthStore()
const username = ref('')
const password = ref('')
const isAdmin = ref(false)
const busy = ref(false)
const error = ref('')
const ready = computed(() => username.value.length > 0 && password.value.length >= authStore.minPasswordLength)

async function add() {
  busy.value = true
  error.value = ''
  try {
    await props.accounts.create({ username: username.value, password: password.value, isAdmin: isAdmin.value })
    emit('close')
  } catch (err) {
    error.value = err.message || 'The account could not be added.'
  } finally {
    busy.value = false
  }
}
</script>

<style scoped src="./admin.css"></style>
