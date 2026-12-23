// What on the Settings page says "Not saved yet": every save button reports here while it is there.
import { onUnmounted } from 'vue'

const reports = new Set()

export function reportUnsaved(isUnsaved) {
  reports.add(isUnsaved)
  onUnmounted(() => reports.delete(isUnsaved))
}

export function anythingUnsaved() {
  return [...reports].some((isUnsaved) => isUnsaved())
}
