<template>
  <fieldset class="may">
    <legend>{{ user.username }} may</legend>
    <label v-for="tick in ticks" :key="tick.key" class="check">
      <input type="checkbox" :checked="tick.on" :disabled="saving || tick.always" @change="change(tick, $event.target)" />
      <span>{{ tick.title }}<small>{{ tick.always ? 'Admins always may.' : tick.text }}</small></span>
    </label>
  </fieldset>
</template>

<script setup>
import { computed } from 'vue'
import { USER_TICKS } from './userTicks.js'

const props = defineProps({
  user: { type: Object, required: true },
  saving: { type: Boolean, default: false },
  // Saves a change and answers whether the server took it.
  save: { type: Function, required: true },
})

const ticks = computed(() => USER_TICKS.map((tick) => {
  const always = tick.adminsAlways === true && props.user.isAdmin === true
  return { ...tick, always, on: always || props.user.may[tick.key] === true }
}))

async function change({ key, title }, box) {
  const on = box.checked
  const saved = await props.save({ may: { [key]: on } }, `Saved. ${title}: ${on ? 'allowed' : 'not allowed'}.`)
  if (!saved) box.checked = !on
}
</script>

<style scoped src="./admin.css"></style>

<style scoped>
.may {
  display: grid;
  gap: 0.6rem;
  border: none;
}

legend {
  margin-bottom: 0.4rem;
  font-weight: 600;
}
</style>
