<template>
  <AdminDialog
    :title="`Delete ${user.username}?`"
    action="Delete account"
    danger
    :busy="busy"
    :disabled="typed !== user.username"
    :error="error"
    @close="$emit('close')"
    @confirm="remove"
  >
    <p><strong>This is deleted for good:</strong> the account, its own library with every file, its tags, pools and comments, and its sign-ins.</p>
    <p><strong>This stays:</strong> what {{ user.username }} added to the server library.</p>
    <p class="note">To only keep {{ user.username }} out, deactivate the account instead.</p>
    <label class="field">
      <span>Type <strong>{{ user.username }}</strong> to confirm</span>
      <input v-model="typed" autocomplete="off" autocapitalize="off" spellcheck="false" />
    </label>
  </AdminDialog>
</template>

<script setup>
import { ref } from 'vue'
import AdminDialog from './AdminDialog.vue'

const props = defineProps({
  user: { type: Object, required: true },
  // The object returned by useAdminUsers().
  accounts: { type: Object, required: true },
})
const emit = defineEmits(['close'])

const typed = ref('')
const busy = ref(false)
const error = ref('')

async function remove() {
  if (typed.value !== props.user.username) return
  busy.value = true
  error.value = ''
  try {
    await props.accounts.remove(props.user)
    emit('close')
  } catch (err) {
    error.value = err.message || 'The account could not be deleted.'
  } finally {
    busy.value = false
  }
}
</script>

<style scoped src="./admin.css"></style>
