<template>
  <SignInFrame>
    <template v-if="!authStore.hasUsers">
      <h1>Create the admin account</h1>
      <p class="section-description">
        No accounts exist yet. Create the first one - it becomes the admin
        account and every post, pool, and favorite already in this library
        will be assigned to it.
      </p>
      <form @submit.prevent="handleBootstrap">
        <div class="form-group">
          <label>Username</label>
          <input v-model.trim="username" type="text" autocomplete="username" required />
        </div>
        <div class="form-group">
          <label>Password</label>
          <input v-model="password" type="password" autocomplete="new-password" required :minlength="authStore.minPasswordLength" aria-describedby="password-help" />
          <small id="password-help" class="field-help">At least {{ authStore.minPasswordLength }} characters.</small>
        </div>
        <div v-if="authStore.setupCodeNeeded" class="form-group">
          <label for="setup-code">Setup code</label>
          <input id="setup-code" v-model.trim="setupCode" type="text" autocomplete="off" spellcheck="false" aria-describedby="setup-code-help" required />
          <small id="setup-code-help" class="field-help">
            It is in the server's log, unless whoever runs the server chose one. It shows that this server is yours.
          </small>
        </div>
        <p v-if="error" class="login-error" role="alert">{{ error }}</p>
        <button class="btn" type="submit" :disabled="submitting">
          {{ submitting ? 'Creating…' : 'Create admin account' }}
        </button>
      </form>
    </template>

    <template v-else>
      <h1>Log in</h1>
      <form @submit.prevent="handleLogin">
        <div class="form-group">
          <label>Username</label>
          <input v-model.trim="username" type="text" autocomplete="username" required />
        </div>
        <div class="form-group">
          <label>Password</label>
          <input v-model="password" type="password" autocomplete="current-password" required />
        </div>
        <p v-if="error" class="login-error" role="alert">{{ error }}</p>
        <button class="btn" type="submit" :disabled="submitting">
          {{ submitting ? 'Logging in…' : 'Log in' }}
        </button>
      </form>
      <p v-if="authStore.signUpMode !== 'off' || authStore.hasTerms" class="links">
        <router-link v-if="authStore.signUpMode !== 'off'" :to="{ path: '/sign-up', query: route.query }">Make an account</router-link>
        <router-link v-if="authStore.hasTerms" to="/terms">Terms of use</router-link>
      </p>
    </template>
  </SignInFrame>
</template>

<script setup>
import { ref, onMounted } from 'vue'
import { useRoute } from 'vue-router'
import { useAfterSignIn } from './afterSignIn.js'
import { useAuthStore } from './auth.js'
import { signInError } from './signInError.js'
import SignInFrame from './SignInFrame.vue'

const authStore = useAuthStore()
const route = useRoute()
const redirectAfterLogin = useAfterSignIn()

const username = ref('')
const password = ref('')
const setupCode = ref('')
const submitting = ref(false)
const error = ref('')

onMounted(async () => {
  await authStore.fetchStatus()
})

async function handleBootstrap() {
  error.value = ''
  submitting.value = true
  try {
    await authStore.bootstrapAdmin(username.value, password.value, setupCode.value || undefined)
    redirectAfterLogin()
  } catch (err) {
    error.value = signInError(err, 'Failed to create the admin account')
  } finally {
    submitting.value = false
  }
}

async function handleLogin() {
  error.value = ''
  submitting.value = true
  try {
    await authStore.login(username.value, password.value)
    redirectAfterLogin()
  } catch (err) {
    error.value = signInError(err, 'Invalid username or password')
  } finally {
    submitting.value = false
  }
}
</script>

<style scoped src="./signIn.css"></style>
