<template>
  <SettingItem id="booru-search" :status="status" v-slot="{ control }">
    <input
      v-bind="control"
      type="checkbox"
      :checked="enabled"
      :disabled="loading || saving"
      @change="onToggle($event.target.checked)"
    />
  </SettingItem>
</template>

<script setup>
import { onMounted, ref } from 'vue'
import api from '../api/client'
import SettingItem from './settings/SettingItem.vue'
import { useAuthStore } from '../stores/auth'

const authStore = useAuthStore()

const enabled = ref(false)
const loading = ref(false)
const saving = ref(false)
const status = ref({ show: false, success: true, message: '' })

function errorText(error, action) {
  const reason = (error?.message || 'Request failed').replace(/\.$/, '')
  const hint = error?.status === 403 ? ' Only admin accounts can change this setting.' : ''
  return `Could not ${action} the booru search setting: ${reason}.${hint}`
}

async function load() {
  loading.value = true
  status.value = { show: false, success: true, message: '' }
  try {
    const data = await api.getBooruSearchSettings()
    enabled.value = data?.enabled === true
  } catch (error) {
    status.value = { show: true, success: false, message: errorText(error, 'load') }
  } finally {
    loading.value = false
  }
}

async function onToggle(next) {
  const previous = enabled.value
  enabled.value = next === true
  saving.value = true
  status.value = { show: false, success: true, message: '' }
  try {
    const data = await api.updateBooruSearchSettings(enabled.value)
    enabled.value = data?.enabled === true
    // The admin's own source picker reads canBrowseBoorus from /api/auth/me,
    // so refresh it here instead of waiting for the next page load.
    await authStore.fetchMe()
    status.value = {
      show: true,
      success: true,
      message: enabled.value
        ? 'Saved. Everyone can search booru sites now.'
        : 'Saved. Booru search is off for everyone.',
    }
  } catch (error) {
    enabled.value = previous
    status.value = { show: true, success: false, message: errorText(error, 'save') }
  } finally {
    saving.value = false
  }
}

onMounted(() => {
  if (authStore.isAdmin) load()
})
</script>
