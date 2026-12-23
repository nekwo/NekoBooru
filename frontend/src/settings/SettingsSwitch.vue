<template>
  <SettingItem :id="id" :status="status">
    <template #default="{ control }">
      <input v-bind="control" type="checkbox" :checked="enabled" :disabled="state !== 'ready' || saving" @change="change" />
    </template>
    <template v-if="state === 'failed' || $slots.default" #after>
      <div v-if="state === 'failed'" class="settings-inline">
        <p class="settings-note" role="alert">Could not load this.</p>
        <button type="button" class="btn btn-secondary btn-sm" @click="load">Try again</button>
      </div>
      <slot v-else />
    </template>
  </SettingItem>
</template>

<script setup>
import { onMounted } from 'vue'
import { SettingItem } from './parts'
import { useServerSwitch } from './useServerSwitch.js'

const props = defineProps({
  // A row in settingsIndex.js.
  id: { type: String, required: true },
  // What useServerSwitch() takes.
  how: { type: Object, required: true },
})

const { state, enabled, saving, status, load, set } = useServerSwitch(props.how)

async function change({ target }) {
  target.checked = await set(target.checked)
}

onMounted(load)
</script>
