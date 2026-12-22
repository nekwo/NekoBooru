// Which settings group is on screen and which of its sections are open. Both
// are remembered in this browser.
import { computed, ref } from 'vue'
import { SETTINGS_GROUPS, findSection } from '../components/settings/settingsIndex'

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

export function useSettingsLayout() {
  const savedGroup = localStorage.getItem(GROUP_KEY)
  const activeGroupId = ref(SETTINGS_GROUPS.some((group) => group.id === savedGroup) ? savedGroup : SETTINGS_GROUPS[0].id)
  const openSections = ref(readSections())

  const activeGroup = computed(() => SETTINGS_GROUPS.find((group) => group.id === activeGroupId.value))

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

  return { activeGroupId, activeGroup, selectGroup, isSectionOpen, toggleSection }
}
