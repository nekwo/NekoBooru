<template>
  <div v-if="!isConnected" class="backend-status" role="alert">
    <div class="status-banner">
      <span class="status-icon" aria-hidden="true">⚠️</span>
      <div class="status-content">
        <strong>NekoBooru does not answer</strong>
        <p>Your connection may be gone, or the server is off or restarting. It is asked again every few seconds, and this goes away once it answers.</p>
        <button type="button" class="btn btn-sm" @click="checkConnection">Try now</button>
      </div>
    </div>
  </div>
</template>

<script setup>
import { ref, onMounted, onUnmounted } from 'vue'
import api from '../api'

const isConnected = ref(true)
let checkInterval = null

async function checkConnection() {
  try {
    await api.checkHealth()
    isConnected.value = true
  } catch (e) {
    isConnected.value = false
  }
}

onMounted(() => {
  checkConnection()
  // Check every 5 seconds
  checkInterval = setInterval(checkConnection, 5000)
})

onUnmounted(() => {
  if (checkInterval) {
    clearInterval(checkInterval)
  }
})
</script>

<style scoped>
.backend-status {
  position: fixed;
  top: 60px;
  left: 0;
  right: 0;
  z-index: 1000;
  padding: 1rem;
  animation: slideDown 0.3s ease-out;
}

@keyframes slideDown {
  from {
    transform: translateY(-100%);
    opacity: 0;
  }
  to {
    transform: translateY(0);
    opacity: 1;
  }
}

.status-banner {
  max-width: 1600px;
  margin: 0 auto;
  background: var(--warning);
  color: #2d2a26; /* on this yellow in both themes */
  border: 1px solid var(--border);
  border-radius: 0.5rem;
  padding: 1rem 1.5rem;
  display: flex;
  align-items: flex-start;
  gap: 1rem;
  box-shadow: 0 4px 12px var(--shadow-lg);
}

.status-icon {
  font-size: 1.5rem;
  flex-shrink: 0;
}

.status-content {
  flex: 1;
}

.status-content strong {
  display: block;
  margin-bottom: 0.5rem;
  font-size: 1rem;
}

.status-content p {
  margin-bottom: 0.75rem;
  font-size: 0.9rem;
}
</style>
