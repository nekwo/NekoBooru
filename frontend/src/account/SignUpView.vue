<template>
  <SignInFrame>
    <h1>Make an account</h1>
    <p v-if="state === 'loading'" class="field-help" role="status">Loading…</p>
    <template v-else-if="state === 'failed'">
      <p class="login-error" role="alert">The server did not answer.</p>
      <button type="button" class="btn" @click="load">Try again</button>
    </template>
    <p v-else-if="authStore.signUpMode === 'off'">
      You cannot make an account here yourself. Ask whoever runs this server for one.
    </p>
    <form v-else @submit.prevent="signUp">
      <div class="form-group">
        <label for="sign-up-name">Username</label>
        <input id="sign-up-name" v-model.trim="username" type="text" autocomplete="username" maxlength="64" required />
      </div>
      <div class="form-group">
        <label for="sign-up-password">Password</label>
        <input id="sign-up-password" v-model="password" type="password" autocomplete="new-password" required :minlength="authStore.minPasswordLength" aria-describedby="sign-up-password-help" />
        <small id="sign-up-password-help" class="field-help">
          At least {{ authStore.minPasswordLength }} characters. There is no email here: if you lose it, only the admin can set a new one.
        </small>
      </div>
      <div class="form-group">
        <label for="sign-up-repeated">Password again</label>
        <input id="sign-up-repeated" v-model="repeated" type="password" autocomplete="new-password" required />
      </div>
      <div v-if="authStore.signUpMode === 'code'" class="form-group">
        <label for="sign-up-code">Code</label>
        <input id="sign-up-code" v-model.trim="code" type="text" autocomplete="off" spellcheck="false" aria-describedby="sign-up-code-help" required />
        <small id="sign-up-code-help" class="field-help">You get it from whoever runs this server.</small>
      </div>
      <p v-if="authStore.hasTerms" class="agree">
        Having an account means that you agree to the <router-link to="/terms" target="_blank">terms of use</router-link>.
      </p>
      <p v-if="error" class="login-error" role="alert">{{ error }}</p>
      <button class="btn" type="submit" :disabled="submitting">{{ submitting ? 'Making your account…' : 'Make account' }}</button>
    </form>
    <p class="links"><router-link :to="{ path: '/login', query: route.query }">I have an account</router-link></p>
  </SignInFrame>
</template>

<script setup>
import { onMounted, ref } from 'vue'
import { useRoute } from 'vue-router'
import { useAfterSignIn } from './afterSignIn.js'
import { useAuthStore } from './auth.js'
import { signInError } from './signInError.js'
import SignInFrame from './SignInFrame.vue'

const authStore = useAuthStore()
const route = useRoute()
const goOn = useAfterSignIn()

const state = ref('loading')
const username = ref('')
const password = ref('')
const repeated = ref('')
const code = ref('')
const error = ref('')
const submitting = ref(false)

async function load() {
  state.value = 'loading'
  try {
    await authStore.fetchStatus()
    state.value = 'ready'
  } catch {
    state.value = 'failed'
  }
}

async function signUp() {
  error.value = ''
  if (password.value !== repeated.value) {
    error.value = 'The two passwords are not the same.'
    return
  }
  submitting.value = true
  try {
    await authStore.signUp(username.value, password.value, code.value || undefined)
    goOn()
  } catch (err) {
    error.value = signInError(err, 'The account could not be made')
    // Turned off, or a code asked for, since the page was opened.
    if (err.status === 403) authStore.fetchStatus().catch(() => {})
  } finally {
    submitting.value = false
  }
}

onMounted(load)
</script>

<style scoped src="./signIn.css"></style>

<style scoped>
.agree {
  font-size: 0.9rem;
}
</style>
