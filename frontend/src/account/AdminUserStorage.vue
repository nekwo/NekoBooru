<template>
  <form class="storage" @submit.prevent="submit">
    <label :for="`limit-${user.id}`">Storage limit</label>
    <div class="row">
      <input :id="`limit-${user.id}`" v-model="wanted" type="number" min="0" step="any" placeholder="No limit" :aria-describedby="`limit-help-${user.id}`" />
      GB
      <button type="submit" class="btn btn-secondary btn-sm" :disabled="saving || !changed">Save limit</button>
    </div>
    <small :id="`limit-help-${user.id}`" class="note">
      {{ formatBytes(user.storageUsed) }} used, what they added to the server library included. Leave it empty for no limit.
      A limit below what is used deletes nothing: they just cannot add more.
    </small>
  </form>
</template>

<script setup>
import { computed, ref, watch } from 'vue'
import { formatBytes } from '../ui'

const props = defineProps({
  user: { type: Object, required: true },
  saving: { type: Boolean, default: false },
  // Saves a change and answers whether the server took it.
  save: { type: Function, required: true },
})

const GB = 1024 ** 3
const inGb = (bytes) => (bytes == null ? '' : String(Number((bytes / GB).toPrecision(4))))

const wanted = ref('')
const changed = computed(() => String(wanted.value) !== inGb(props.user.storageLimit))
watch(() => props.user.storageLimit, (limit) => { wanted.value = inGb(limit) }, { immediate: true })

function submit() {
  const gb = String(wanted.value)
  props.save({ storageLimit: gb === '' ? null : Math.round(Number(gb) * GB) }, gb === '' ? 'Saved. There is no limit.' : `Saved. The limit is ${gb} GB.`)
}
</script>

<style scoped src="./admin.css"></style>

<style scoped>
.storage {
  display: grid;
  gap: 0.35rem;
}

label {
  font-weight: 600;
}

input {
  width: 8rem;
}
</style>
