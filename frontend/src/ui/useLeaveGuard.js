// Asks before a page is left while something on it would be lost.
import { onMounted, onUnmounted } from 'vue'
import { onBeforeRouteLeave } from 'vue-router'

// `question()` gives the text to ask, or '' when nothing would be lost. For a closed or
// reloaded tab the browser asks in words of its own.
export function useLeaveGuard(question) {
  onBeforeRouteLeave(() => {
    const text = question()
    return !text || window.confirm(text)
  })

  function beforeUnload(event) {
    if (question()) event.preventDefault()
  }
  onMounted(() => window.addEventListener('beforeunload', beforeUnload))
  onUnmounted(() => window.removeEventListener('beforeunload', beforeUnload))
}
