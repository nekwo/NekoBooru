<template>
  <router-view v-slot="{ Component }">
    <keep-alive :include="keepHome ? KEPT : NONE">
      <component :is="Component" />
    </keep-alive>
  </router-view>
</template>

<script setup>
import { keepHome } from './homeKeepAlive.js'

// The app's router view. Only HomeView is ever cached, and only while
// keepHome says so (homeKeepAlive.js); dropping it from `include`
// unmounts the cached instance.
const KEPT = ['HomeView']
const NONE = []
</script>
