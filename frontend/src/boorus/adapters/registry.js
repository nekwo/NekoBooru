import { SITES } from '../sites'
import { danbooruAdapter } from './danbooru.js'
import { e621Adapter } from './e621.js'
import { gelbooruAdapter } from './gelbooru.js'
import { safebooruAdapter } from './safebooru.js'
import { sankakuAdapter } from './sankaku.js'

// Every booru adapter by SITES id (section 3.5 of docs/booru-search-plan.md).
// loadAdapters.js downloads this file the first time a booru is asked for something.
export const ADAPTERS = Object.freeze({
  danbooru: danbooruAdapter,
  e621: e621Adapter,
  sankaku: sankakuAdapter,
  gelbooru: gelbooruAdapter,
  safebooru: safebooruAdapter,
})

// Fail at import time rather than at the first search when the registry and
// the SITES list drift apart.
for (const site of SITES) {
  if (ADAPTERS[site.id]?.id !== site.id) throw new Error(`No adapter registered for booru site ${site.id}`)
}

export function adapterFor(site) {
  return Object.hasOwn(ADAPTERS, site) ? ADAPTERS[site] : null
}
