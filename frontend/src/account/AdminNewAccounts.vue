<template>
  <section class="new-accounts" aria-labelledby="new-accounts-title">
    <div>
      <h4 id="new-accounts-title">What a new account starts with</h4>
      <p class="note">
        For accounts people make themselves and for those you add. Accounts that are here already stay as they are:
        change them in the list below. Admins start without any limits.
      </p>
    </div>
    <p v-if="anyone && start.storageLimit == null" class="unlimited" role="status">
      <strong>Anyone can make an account here, without a storage limit.</strong>
      One person could fill the disk of this server. Set a limit for new accounts.
    </p>
    <AdminStorageLimit id="new-accounts" :limit="start.storageLimit" :saving="saving" :save="save">
      {{ anyone ? 'As long as anyone can make an account, there has to be a limit.' : 'Leave it empty for no limit.' }}
    </AdminStorageLimit>
    <p v-if="message" :class="failed ? 'problem' : 'done'" :role="failed ? 'alert' : 'status'">{{ message }}</p>
    <AdminTicks title="A new account may" :may="start.permissions" :saving="saving" :save="save" />
  </section>
</template>

<script setup>
import { ref } from 'vue'
import AdminStorageLimit from './AdminStorageLimit.vue'
import AdminTicks from './AdminTicks.vue'

const props = defineProps({
  // { storageLimit, permissions }
  start: { type: Object, required: true },
  // Whether anyone can make an account.
  anyone: { type: Boolean, default: false },
  // Sends what changed of `start`; throws what the server refused.
  change: { type: Function, required: true },
})

const saving = ref(false)
const message = ref('')
const failed = ref(false)

// The ticks and the limit save as on an account: whether the server took it.
async function save({ may, ...rest }, done) {
  saving.value = true
  message.value = ''
  try {
    await props.change(may ? { permissions: may } : rest)
    failed.value = false
    message.value = done
    return true
  } catch (err) {
    failed.value = true
    message.value = err.message || 'That could not be saved.'
    return false
  } finally {
    saving.value = false
  }
}
</script>

<style scoped src="./admin.css"></style>

<style scoped>
.new-accounts {
  display: grid;
  gap: 1.1rem;
  padding-top: 1.1rem;
  border-top: 1px solid var(--border);
}

h4 {
  margin-bottom: 0.25rem;
  font-size: 1rem;
}

.unlimited {
  max-width: 72ch;
  padding: 0.75rem 1rem;
  border: 1px solid var(--warning);
  border-radius: 0.5rem;
}

.unlimited strong {
  display: block;
}
</style>
