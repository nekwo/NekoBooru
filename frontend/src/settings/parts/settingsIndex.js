// The one list of what the Settings page contains: its groups, their sections
// and every setting, with the words the page shows and the words search knows.
// Each group's settings are in a file of their own in groups/.
//
// SettingItem.vue takes a setting's title and text from here and will not
// render an id that is missing, so a new setting starts as a row in one of them
// and search finds it from then on.
//
//   hint       what a group holds; memberHint is what a regular account reads,
//              managedHint an admin of a server run by a container
//   scope      who a section affects: 'account', 'browser' or 'server'
//   saves      when a section's changes are kept: 'now', 'button' or 'bar'
//   adminOnly  on a section or a setting; regular accounts never get it, not
//              on the page and not through search
//   publishing on a section that is there only while the server lets accounts publish
//   inviting   the same for accounts that may invite people
//   hosting    on a section or a setting that is there only while other people use the server
//   onManaged  'gone' on a section or a setting that a server run by a container
//              refuses, 'only' on one that is there on such a server alone
//   frozen     on a setting that is built but not offered to anyone until somebody needs it
//   collapsed  starts closed: advanced, or long
//   more       the longer explanation, behind "More detail"
//   words      what people may type that the texts do not say
//   needs      the switch that has to be on before the setting is on the page

import { account } from './groups/account.js'
import { publishing } from './groups/publishing.js'
import { search } from './groups/search.js'
import { uploads } from './groups/uploads.js'
import { aiTagging } from './groups/aiTagging.js'
import { server } from './groups/server.js'

export const SETTINGS_GROUPS = [account, publishing, search, uploads, aiTagging, server]

// The entry above the groups: a list of all their settings, with none of its own.
export const ALL_SETTINGS = { id: 'all', title: 'All', hint: 'Every setting in one list' }

export const SCOPE_LABELS = {
  account: 'Only your account',
  browser: 'Only this browser',
  server: 'Everyone on this server',
}

export const SAVES_LABELS = {
  now: 'Changes save at once.',
  button: 'Press Save to keep changes.',
  bar: 'Press Save AI settings to keep changes.',
}

const sections = new Map()
const settings = new Map()
for (const group of SETTINGS_GROUPS) {
  for (const section of group.sections) {
    sections.set(section.id, { ...section, group })
    for (const setting of section.settings) {
      settings.set(setting.id, {
        ...setting,
        section,
        group,
        adminOnly: section.adminOnly === true || setting.adminOnly === true,
        publishing: section.publishing,
        inviting: section.inviting,
        hosting: section.hosting === true || setting.hosting === true,
        onManaged: section.onManaged || setting.onManaged,
      })
    }
  }
}

export const allSettings = [...settings.values()]

// Whether a section or setting is there at all, for this account on this server.
export function isOffered({ frozen, hosting, adminOnly, publishing, inviting, onManaged }, { isAdmin, managed, forOthers, user }) {
  if (frozen || (hosting && !forOthers)) return false
  if (adminOnly && !isAdmin) return false
  if (publishing && user?.mayPublish !== true) return false
  if (inviting && user?.mayInvite !== true) return false
  return managed ? onManaged !== 'gone' : onManaged !== 'only'
}

// A group with nothing in it for this account is not shown at all.
export function groupsFor(account) {
  return SETTINGS_GROUPS.filter((group) => allSettings.some((setting) => setting.group.id === group.id && isOffered(setting, account)))
}

export function findSection(id) {
  if (!sections.has(id)) throw new Error(`Settings section "${id}" is not in settingsIndex.js`)
  return sections.get(id)
}

export function findSetting(id) {
  if (!settings.has(id)) throw new Error(`Setting "${id}" is not in settingsIndex.js, so search could not find it`)
  return settings.get(id)
}
