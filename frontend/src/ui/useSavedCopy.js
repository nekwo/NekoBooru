// Remembers the last saved value of a form, so the page can say when it holds
// changes that are not saved yet.
import { computed, ref } from 'vue'

export function useSavedCopy(read) {
  const saved = ref(JSON.stringify(read()))
  const dirty = computed(() => JSON.stringify(read()) !== saved.value)

  function markSaved() {
    saved.value = JSON.stringify(read())
  }

  return { dirty, markSaved }
}
