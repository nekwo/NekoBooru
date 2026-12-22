<template>
  <div class="login-view">
    <div class="login-card card" :class="{ wide }">
      <div class="login-logo">
        <span class="logo-ears" aria-hidden="true"></span>
        <span class="logo-neko">Neko</span><span class="logo-booru">Booru</span>
      </div>
      <slot />
    </div>
  </div>
</template>

<script setup>
// The page around what someone without an account can open.
defineProps({
  // For reading rather than filling in.
  wide: { type: Boolean, default: false },
})
</script>

<style scoped>
.login-view {
  min-height: calc(100vh - 60px);
  display: flex;
  align-items: center;
  justify-content: center;
  padding: 1.5rem;
}

.login-card {
  width: 100%;
  max-width: 380px;
  display: flex;
  flex-direction: column;
  gap: 1rem;
}

.login-card.wide {
  max-width: 44rem;
}

.login-logo {
  display: flex;
  align-items: center;
  justify-content: center;
  gap: 0;
  font-size: 1.5rem;
  font-weight: 700;
  margin-bottom: 0.5rem;
}
</style>
