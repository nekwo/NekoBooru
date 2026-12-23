<template>
  <form class="storage" @submit.prevent="submit">
    <label :for="`limit-${id}`">Storage limit</label>
    <div class="row">
      <input :id="`limit-${id}`" v-model="wanted" type="number" min="0" step="any" placeholder="No limit" :aria-describedby="`limit-help-${id}`" />
      GB
      <button type="submit" class="btn btn-secondary btn-sm" :disabled="saving || !changed">{{ action }}</button>
    </div>
    <small :id="`limit-help-${id}`" class="note"><slot /></small>
  </form>
</template>

<script setup>
import { computed, ref, watch } from 'vue'

const props = defineProps({
  // Tells this limit's field from others on the page.
  id: { type: [Number, String], required: true },
  // In bytes; null: none.
  limit: { type: Number, default: null },
  action: { type: String, default: 'Save limit' },
  saving: { type: Boolean, default: false },
  // Saves a change and answers whether the server took it.
  save: { type: Function, required: true },
})

const GB = 1024 ** 3
const inGb = (bytes) => (bytes == null ? '' : String(Number((bytes / GB).toPrecision(4))))

const wanted = ref('')
const changed = computed(() => String(wanted.value) !== inGb(props.limit))
watch(() => props.limit, (limit) => { wanted.value = inGb(limit) }, { immediate: true })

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
