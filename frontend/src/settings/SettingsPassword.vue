<template>
  <SettingItem id="change-password" kind="group" :status="passwordStatus">
    <form class="password-form" @submit.prevent="changePassword">
      <!-- For password managers: which account the new password belongs to. -->
      <input type="text" autocomplete="username" :value="authStore.user?.username" readonly hidden />
      <label for="current-password">Current password</label>
      <input id="current-password" v-model="currentPassword" type="password" autocomplete="current-password" />
      <label for="new-password">New password</label>
      <input id="new-password" v-model="newPassword" type="password" autocomplete="new-password" aria-describedby="new-password-help" />
      <label for="repeated-password">New password again</label>
      <input id="repeated-password" v-model="repeatedPassword" type="password" autocomplete="new-password" aria-describedby="new-password-help" />
      <p id="new-password-help" :class="newPasswordProblem ? 'settings-warning' : 'settings-note'" aria-live="polite">
        {{ newPasswordProblem || `At least ${authStore.minPasswordLength} characters.` }}
      </p>
      <button type="submit" class="btn btn-secondary" :disabled="!canChange">{{ changing ? 'Changing...' : 'Change password' }}</button>
    </form>
  </SettingItem>
</template>

<script setup>
import { SettingItem } from './parts'
import { useAuthStore } from '../account'
import { useSettingsPassword } from './useSettingsPassword.js'

const props = defineProps({
  // The object returned by useSettingsAccount().
  account: {
    type: Object,
    required: true,
  },
})

const authStore = useAuthStore()
const {
  currentPassword,
  newPassword,
  repeatedPassword,
  newPasswordProblem,
  canChange,
  changing,
  passwordStatus,
  changePassword,
} = useSettingsPassword({ account: props.account })
</script>

<style scoped>
.password-form {
  display: grid;
  grid-template-columns: minmax(8rem, auto) minmax(0, 17rem);
  gap: 0.6rem 1rem;
  align-items: center;
  justify-content: start;
}

.password-form label {
  color: var(--text-primary);
  font-size: 0.9rem;
}

.password-form p,
.password-form button {
  grid-column: 2;
  justify-self: start;
}

@media (max-width: 600px) {
  .password-form {
    grid-template-columns: minmax(0, 1fr);
    gap: 0.35rem;
  }

  .password-form input {
    margin-bottom: 0.35rem;
  }

  .password-form p,
  .password-form button {
    grid-column: 1;
  }
}
</style>
