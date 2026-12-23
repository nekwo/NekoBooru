// Looking at one booru before it is added. Looking never adds anything: that takes add().
import { ref } from 'vue'
import { savedBoorusApi } from '../api'
import { useSavedBoorusStore } from '../boorus'
import { inWords } from './refusals.js'

export function usePreview() {
  const saved = useSavedBoorusStore()
  const address = ref('') // Of what is shown, or being asked for.
  const booru = ref(null)
  const state = ref('') // '', 'loading', 'ready' or 'failed'
  const problem = ref('')
  const adding = ref(false)
  let latest = 0

  async function look(wanted) {
    const asked = ++latest
    address.value = wanted
    booru.value = null
    problem.value = ''
    state.value = 'loading'
    try {
      const answer = await savedBoorusApi.preview(wanted)
      if (asked !== latest) return
      booru.value = answer
      state.value = 'ready'
    } catch (error) {
      if (asked !== latest) return
      problem.value = inWords(error)
      state.value = 'failed'
    }
  }

  function close() {
    latest += 1
    address.value = ''
    booru.value = null
    problem.value = ''
    state.value = ''
  }

  // Resolves to the saved booru, or null when it was not added.
  async function add() {
    if (adding.value) return null
    adding.value = true
    problem.value = ''
    try {
      const added = await savedBoorusApi.add(address.value)
      await saved.load()
      close()
      return added
    } catch (error) {
      problem.value = inWords(error)
      return null
    } finally {
      adding.value = false
    }
  }

  return { address, booru, state, problem, adding, look, close, add }
}
