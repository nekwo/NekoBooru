<template>
  <section>
    <div class="page-head">
      <h2>Users</h2>
      <button type="button" class="btn" @click="adding = true">Add user</button>
    </div>

    <AdminSignUp v-if="authStore.forOthers" />

    <p v-if="state === 'loading'" class="note" role="status">Loading…</p>
    <div v-else-if="state === 'failed'" class="row">
      <p class="problem" role="alert">The accounts could not be loaded.</p>
      <button type="button" class="btn btn-secondary btn-sm" @click="tryAgain">Try again</button>
    </div>
    <template v-else>
      <input
        v-if="users.length > FEW"
        v-model.trim="wanted"
        type="search"
        class="find-user"
        placeholder="Find an account"
        aria-label="Find an account by name"
      />
      <ul class="users card">
        <AdminUserRow v-for="user in shown" :key="user.id" :user="user" :accounts="accounts" />
      </ul>
      <p v-if="!shown.length" class="note" role="status">No account has “{{ wanted }}” in its name.</p>
    </template>

    <AdminUserAdd v-if="adding" :accounts="accounts" @close="adding = false" />
  </section>
</template>

<script setup>
import { computed, onMounted, ref } from 'vue'
import AdminSignUp from './AdminSignUp.vue'
import AdminUserAdd from './AdminUserAdd.vue'
import AdminUserRow from './AdminUserRow.vue'
import { useAuthStore } from './auth.js'
import { useAdminUsers } from './useAdminUsers.js'

// Up to this many are found by looking.
const FEW = 8

const authStore = useAuthStore()
const accounts = useAdminUsers()
const { users, state, load, tryAgain } = accounts

const adding = ref(false)
const wanted = ref('')
const shown = computed(() => users.value.filter((user) => user.username.toLowerCase().includes(wanted.value.toLowerCase())))

onMounted(() => {
  load()
  authStore.fetchStatus().catch(() => {}) // The server refuses a short password by itself.
})
</script>

<style scoped src="./admin.css"></style>

<style scoped>
.find-user {
  width: 100%;
  max-width: 22rem;
  margin-bottom: 0.75rem;
}

.users {
  padding: 0;
  list-style: none;
}
</style>
