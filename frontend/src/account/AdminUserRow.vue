<template>
  <li class="user" :class="{ off: !user.isActive }">
    <button type="button" class="user-head" :aria-expanded="open" @click="open = !open">
      <span class="chevron" aria-hidden="true"></span>
      <span class="user-name">
        {{ user.username }}
        <small v-if="user.id === authStore.user?.id">you</small>
        <small v-if="user.isAdmin">admin</small>
        <small v-if="!user.isActive">deactivated</small>
        <span v-if="differences" class="user-differences">{{ differences }}</span>
      </span>
      <span v-if="user.storageUsed != null" class="user-space" :class="{ full }">
        {{ formatBytes(user.storageUsed) }}{{ user.storageLimit == null ? '' : ` of ${formatBytes(user.storageLimit)}` }}
        <span v-if="full">(full)</span>
      </span>
      <span class="user-since">since {{ formatDate(user.createdAt) }}</span>
    </button>

    <div v-if="open" class="user-body">
      <p class="note since-inside">Account since {{ formatDate(user.createdAt) }}</p>
      <!-- An older server knows neither of the two. -->
      <AdminTicks v-if="user.may" :title="`${user.username} may`" :may="user.may" :is-admin="user.isAdmin === true" :saving="saving" :save="save" />
      <AdminStorageLimit v-if="authStore.forOthers && user.storageUsed != null" :id="user.id" :limit="user.storageLimit" :saving="saving" :save="save">
        {{ formatBytes(user.storageUsed) }} used, what they added to the server library included. Leave it empty for no limit.
        A limit below what is used deletes nothing: they just cannot add more.
      </AdminStorageLimit>
      <div class="row">
        <button type="button" class="btn btn-secondary btn-sm" @click="dialog = 'password'">Set a new password</button>
        <button v-if="user.id !== authStore.user?.id" type="button" class="btn btn-secondary btn-sm" :disabled="saving" @click="toggleActive">
          {{ user.isActive ? 'Deactivate' : 'Reactivate' }}
        </button>
        <button v-if="user.id !== authStore.user?.id" type="button" class="btn btn-danger btn-sm" @click="dialog = 'delete'">Delete account</button>
      </div>
      <p v-if="message" :class="failed ? 'problem' : 'done'" :role="failed ? 'alert' : 'status'">{{ message }}</p>
    </div>

    <AdminUserPassword v-if="dialog === 'password'" :user="user" :accounts="accounts" @saved="say('The new password is set.')" @close="dialog = ''" />
    <AdminUserDelete v-if="dialog === 'delete'" :user="user" :accounts="accounts" @close="dialog = ''" />
  </li>
</template>

<script setup>
import { computed, ref } from 'vue'
import { formatBytes, serverTime } from '../ui'
import AdminStorageLimit from './AdminStorageLimit.vue'
import AdminTicks from './AdminTicks.vue'
import AdminUserDelete from './AdminUserDelete.vue'
import AdminUserPassword from './AdminUserPassword.vue'
import { useAuthStore } from './auth.js'
import { differencesOf } from './userTicks.js'

const props = defineProps({
  user: { type: Object, required: true },
  // The object returned by useAdminUsers().
  accounts: { type: Object, required: true },
})

const authStore = useAuthStore()
const open = ref(false)
const dialog = ref('')
const saving = ref(false)
const message = ref('')
const failed = ref(false)
const differences = computed(() => differencesOf(props.user))
const full = computed(() => props.user.storageLimit != null && props.user.storageUsed >= props.user.storageLimit)

function say(text, isProblem = false) {
  message.value = text
  failed.value = isProblem
}

// Whether the server took it.
async function save(patch, done) {
  saving.value = true
  say('')
  try {
    await props.accounts.change(props.user, patch)
    say(done)
    return true
  } catch (err) {
    say(err.message || 'That could not be saved.', true)
    return false
  } finally {
    saving.value = false
  }
}

function toggleActive() {
  const { username, isActive } = props.user
  save({ isActive: !isActive }, isActive ? `${username} can no longer sign in. Nothing was deleted.` : `${username} can sign in again.`)
}

function formatDate(value) {
  return value ? serverTime(value).toLocaleDateString() : ''
}
</script>

<style scoped src="./admin.css"></style>

<style scoped>
.user + .user {
  border-top: 1px solid var(--border);
}

.user-head {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 0.15rem 0.75rem;
  width: 100%;
  padding: 0.7rem 1rem;
  border: none;
  border-radius: inherit;
  background: none;
  color: var(--text-primary);
  font-size: 0.95rem;
  text-align: left;
}

.user-head:hover {
  background: var(--bg-secondary);
}

.user-head:focus-visible {
  outline: 2px solid var(--accent);
  outline-offset: -2px;
}

.chevron {
  flex: none;
  width: 0.45rem;
  height: 0.45rem;
  border-right: 2px solid var(--text-secondary);
  border-bottom: 2px solid var(--text-secondary);
  transform: rotate(-45deg);
}

[aria-expanded='true'] .chevron {
  transform: rotate(45deg);
}

.user-name {
  flex: 1;
  min-width: 8rem;
  font-weight: 600;
  overflow-wrap: anywhere;
}

.off .user-name {
  color: var(--text-secondary);
}

.user-name small {
  margin-left: 0.35rem;
  padding: 0.1rem 0.5rem;
  border-radius: 1rem;
  background: var(--bg-tertiary);
  color: var(--text-secondary);
  font-weight: 500;
}

.user-differences {
  display: block;
  color: var(--text-secondary);
  font-size: 0.8rem;
  font-weight: 400;
}

.full {
  color: color-mix(in srgb, var(--coral) 60%, var(--text-primary));
}

.user-space {
  font-size: 0.9rem;
}

.user-since {
  color: var(--text-secondary);
  font-size: 0.85rem;
}

.user-body {
  display: grid;
  gap: 1.1rem;
  padding: 0.35rem 1rem 1.1rem 2.2rem;
}

.since-inside {
  display: none;
}

@media (max-width: 600px) {
  .user-since {
    display: none;
  }

  .since-inside {
    display: block;
  }

  .user-body {
    padding-left: 1rem;
  }
}
</style>
