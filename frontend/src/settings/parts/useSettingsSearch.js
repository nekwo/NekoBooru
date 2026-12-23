// Search over the settings in settingsIndex.js. Finds single settings by their
// title, texts and synonyms, and never looks at rows that are not offered to
// this account.
import { computed, ref } from 'vue'
import { SETTINGS_GROUPS, allSettings, findSetting, isOffered } from './settingsIndex.js'

export const settingsSearchKey = Symbol('settingsSearch')

const FILLER = new Set(['a', 'an', 'the', 'my', 'to', 'of', 'for', 'in', 'is', 'do', 'i', 'how', 'where', 'can'])

function wordsOf(text) {
  return String(text || '').toLowerCase().match(/[\p{L}\p{N}]+/gu) || []
}

// A term finds the words that start with it, and "folders" also finds "folder".
export function wordMatches(word, term) {
  return word.startsWith(term) || (term.length > 3 && term.endsWith('s') && word.startsWith(term.slice(0, -1)))
}

export function textMatches(text, terms) {
  const words = wordsOf(text)
  return terms.every((term) => words.some((word) => wordMatches(word, term)))
}

// `account` is the auth store: who looks, and on what kind of server. `hiddenSections`:
// ids of sections that are not on the page although they are offered.
export function useSettingsSearch({ account, switches, extraWords, hiddenSections = ref([]) }) {
  const query = ref('')
  const terms = computed(() => {
    const words = wordsOf(query.value)
    const useful = words.filter((word) => !FILLER.has(word))
    return useful.length ? useful : words
  })
  const searching = computed(() => terms.value.length > 0)

  // The switch that keeps a setting off the page, or null when it is there.
  function blockedBy(setting) {
    if (!setting.needs) return null
    const parent = findSetting(setting.needs)
    return blockedBy(parent) || (switches.value[parent.id] ? null : parent)
  }

  const found = computed(() => {
    if (!searching.value) return []
    const allowed = allSettings.filter((setting) => isOffered(setting, account) && !hiddenSections.value.includes(setting.section.id))
    const own = allowed.filter((setting) => textMatches(
      [setting.title, setting.description, setting.more, setting.words, extraWords.value[setting.id]].join(' '),
      terms.value,
    ))
    // A section's own name brings up all of it, unless a setting in it is the closer match.
    const answered = new Set(own.map((setting) => setting.section.id))
    return allowed.filter((setting) => (
      answered.has(setting.section.id) ? own.includes(setting) : textMatches(setting.section.title, terms.value)
    ))
  })

  // What to show, and per switch the matches that appear once it is on.
  const results = computed(() => {
    const shown = new Set()
    const waiting = {}
    for (const setting of found.value) {
      const parent = blockedBy(setting)
      if (!parent) {
        shown.add(setting.id)
      } else if (isOffered(parent, account)) {
        shown.add(parent.id)
        waiting[parent.id] = [...(waiting[parent.id] || []), setting.title]
      }
    }
    return { shown, waiting }
  })

  const counts = computed(() => Object.fromEntries(SETTINGS_GROUPS.map((group) => [
    group.id,
    [...results.value.shown].filter((id) => findSetting(id).group.id === group.id).length,
  ])))

  const isShown = (id) => !searching.value || results.value.shown.has(id)
  const isSectionShown = (section) => !searching.value || section.settings.some((setting) => results.value.shown.has(setting.id))

  return { query, terms, searching, results, counts, isShown, isSectionShown }
}
