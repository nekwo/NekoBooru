<template>
  <SignInFrame wide>
    <h1>Terms of use</h1>
    <p v-if="state === 'loading'" class="field-help" role="status">Loading…</p>
    <template v-else-if="state === 'failed'">
      <p class="login-error" role="alert">The terms could not be loaded.</p>
      <button type="button" class="btn" @click="load">Try again</button>
    </template>
    <p v-else-if="!text" class="field-help">This server has no terms.</p>
    <p v-else class="terms-text">{{ text }}</p>
    <p class="links">
      <router-link v-if="authStore.isAuthenticated" to="/">Back to the posts</router-link>
      <router-link v-else to="/login">Back to the sign-in page</router-link>
    </p>
  </SignInFrame>
</template>

<script setup>
import { onMounted, ref } from 'vue'
import { api } from '../api'
import { useAuthStore } from './auth.js'
import SignInFrame from './SignInFrame.vue'

const authStore = useAuthStore()
const state = ref('loading')
const text = ref('')

async function load() {
  state.value = 'loading'
  try {
    text.value = (await api.getTerms()).text || ''
    state.value = 'ready'
  } catch {
    state.value = 'failed'
  }
}

onMounted(load)
</script>

<style scoped src="./signIn.css"></style>

<style scoped>
.terms-text {
  white-space: pre-wrap;
  overflow-wrap: anywhere;
}
</style>
