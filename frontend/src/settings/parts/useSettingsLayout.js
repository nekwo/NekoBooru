// Which settings group is on screen and which of its sections are open. Both
// are remembered in this browser.
import { computed, ref } from 'vue'
import { findSection } from './settingsIndex.js'

export const settingsLayoutKey = Symbol('settingsLayout')

const GROUP_KEY = 'nekobooru.settingsGroup'
const SECTIONS_KEY = 'nekobooru.settingsSectionsOpen'

function readSections() {
  try {
    const saved = JSON.parse(localStorage.getItem(SECTIONS_KEY) || '{}')
    return saved && typeof saved === 'object' ? saved : {}
  } catch {
    return {}
  }
}

export function useSettingsLayout(groups) {
  const savedGroup = localStorage.getItem(GROUP_KEY)
  const activeGroupId = ref(groups.some((group) => group.id === savedGroup) ? savedGroup : groups[0].id)
  const openSections = ref(readSections())

  const activeGroup = computed(() => groups.find((group) => group.id === activeGroupId.value))

  function selectGroup(id) {
    activeGroupId.value = id
    localStorage.setItem(GROUP_KEY, id)
  }

  function isSectionOpen(id) {
    return openSections.value[id] ?? !findSection(id).collapsed
  }

  function toggleSection(id) {
    openSections.value = { ...openSections.value, [id]: !isSectionOpen(id) }
    localStorage.setItem(SECTIONS_KEY, JSON.stringify(openSections.value))
  }

  // For a link to one section; an id that is not here changes nothing. True when it is.
  function showSection(id) {
    const group = groups.find(({ sections }) => sections.some((section) => section.id === id))
    if (!group) return false
    selectGroup(group.id)
    if (!isSectionOpen(id)) toggleSection(id)
    return true
  }

  return { activeGroupId, activeGroup, selectGroup, isSectionOpen, toggleSection, showSection }
}
