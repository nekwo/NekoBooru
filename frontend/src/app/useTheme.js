import { ref, watch } from 'vue'

// Dark unless light was chosen before. The theme class lives on <html>: body's
// text colour and anything teleported to <body> resolve the palette from there,
// not from #app.
export function useTheme() {
  const isDarkMode = ref(localStorage.getItem('darkMode') !== 'false')

  watch(isDarkMode, (dark) => {
    document.documentElement.classList.toggle('dark-mode', dark)
  }, { immediate: true })

  function toggleDarkMode() {
    isDarkMode.value = !isDarkMode.value
    localStorage.setItem('darkMode', isDarkMode.value)
  }

  return { isDarkMode, toggleDarkMode }
}
