import { defineStore } from 'pinia'
import { computed, reactive, shallowRef, watch } from 'vue'
import { knownSites, knownSourceIds, LIBRARY_SOURCE, SAFETY_ORDER } from '../sites'

// Which sources the home search shows (the library and/or boorus), how
// remote results are laid out (section 3.8 of docs/booru-search-plan.md),
// and which ratings each booru may show on top of the global safety filter.
// What is ticked in the picker is kept in localStorage. It is mirrored into the
// URL (?sources=, ?layout=, ?ratings=) with router.replace, so a link reproduces
// the view and Back does not step through every tick. An address that says
// otherwise ("Search it" on a saved booru, a link) counts for its own view only.

export const SOURCES_STORAGE_KEY = 'nekobooru.remoteSources'
export const LAYOUT_STORAGE_KEY = 'nekobooru.remoteLayout'
export const RATINGS_STORAGE_KEY = 'nekobooru.remoteRatings'
export const LAYOUTS = ['grouped', 'interleaved']
// ?ratings=e621:sq,danbooru:s - a site's allowed ratings, one letter each.
const RATING_LETTERS = { safe: 's', sketchy: 'q', unsafe: 'e' }
const DEFAULT_SOURCES = [LIBRARY_SOURCE]
const HOME_ROUTE = 'home'

// Every booru has ratings of its own; the library follows the global filter alone.
const ratedSites = () => knownSites().map((site) => site.id)

// Known ids in display order, duplicates and unknowns dropped.
function normalizeSources(list) {
  const wanted = new Set((Array.isArray(list) ? list : []).map((id) => String(id ?? '').trim()))
  return knownSourceIds().filter((id) => wanted.has(id))
}

function sourcesFromParam(value) {
  const raw = Array.isArray(value) ? value.join(',') : String(value ?? '')
  return normalizeSources(raw.split(','))
}

function loadSources() {
  try {
    const saved = normalizeSources(JSON.parse(localStorage.getItem(SOURCES_STORAGE_KEY) || '[]'))
    return saved.length ? saved : [...DEFAULT_SOURCES]
  } catch {
    return [...DEFAULT_SOURCES]
  }
}

const allRatings = () => Object.fromEntries(SAFETY_ORDER.map((level) => [level, true]))

// Every booru with all three ratings on, then `partial` applied. A site must
// keep at least one rating; one that would keep none stays all on.
function normalizeRatings(partial) {
  const ratings = {}
  for (const site of ratedSites()) {
    const given = partial && typeof partial === 'object' ? partial[site] : null
    const levels = Object.fromEntries(SAFETY_ORDER.map((level) => [level, given?.[level] !== false]))
    ratings[site] = SAFETY_ORDER.some((level) => levels[level]) ? levels : allRatings()
  }
  return ratings
}

const allOn = (levels) => !levels || SAFETY_ORDER.every((level) => levels[level])

// `kept`: a booru with everything on is named too when what is kept says otherwise.
function ratingsToParam(ratings, kept) {
  const parts = []
  for (const site of ratedSites()) {
    const levels = ratings[site] || allRatings()
    if (allOn(levels) && allOn(kept[site])) continue
    parts.push(`${site}:${SAFETY_ORDER.filter((level) => levels[level]).map((level) => RATING_LETTERS[level]).join('')}`)
  }
  return parts.length ? parts.join(',') : undefined
}

function ratingsFromParam(value) {
  const raw = Array.isArray(value) ? value.join(',') : String(value ?? '')
  const partial = {}
  for (const part of raw.split(',')) {
    const [site, letters = ''] = part.split(':')
    if (!ratedSites().includes(site)) continue
    partial[site] = Object.fromEntries(SAFETY_ORDER.map((level) => [level, letters.includes(RATING_LETTERS[level])]))
  }
  return normalizeRatings(partial)
}

function loadRatings() {
  try {
    return normalizeRatings(JSON.parse(localStorage.getItem(RATINGS_STORAGE_KEY) || '{}'))
  } catch {
    return normalizeRatings({})
  }
}

function loadLayout() {
  try {
    return localStorage.getItem(LAYOUT_STORAGE_KEY) === 'interleaved' ? 'interleaved' : 'grouped'
  } catch {
    return 'grouped'
  }
}

function save(key, value) {
  try {
    localStorage.setItem(key, value)
  } catch {
    // localStorage unavailable (private mode, blocked storage)
  }
}

// The part of a home address that is about its sources; {} when it says nothing.
export function sourcesInAddress(query = {}) {
  const said = {}
  for (const key of ['sources', 'layout', 'ratings']) {
    if (query[key] !== undefined && query[key] !== null) said[key] = [query[key]].flat().join(',')
  }
  return said
}

// The app's router, given by main.js: this store knows only the home route's name.
let router = null

export function mirrorSourcesInto(appRouter) {
  router = appRouter
}

export const useRemoteSourcesStore = defineStore('remoteSources', () => {
  // What the person ticked in the picker.
  const kept = reactive({ sources: loadSources(), layout: loadLayout(), ratings: loadRatings() })
  // What the address of the view on screen says about it, as sourcesInAddress() reads it.
  const address = shallowRef({})

  const sources = computed(() => {
    const said = sourcesFromParam(address.value.sources)
    return said.length ? said : kept.sources
  })
  const layout = computed(() => {
    if (address.value.layout === undefined) return kept.layout
    return address.value.layout === 'interleaved' ? 'interleaved' : 'grouped'
  })
  const ratings = computed(() => (address.value.ratings === undefined ? kept.ratings : ratingsFromParam(address.value.ratings)))

  // The account's saved boorus arrived, or one was added or taken away.
  watch(() => ratedSites().join(), () => {
    kept.sources = loadSources()
    kept.ratings = loadRatings()
  }, { flush: 'sync' })

  const libraryTicked = computed(() => sources.value.includes(LIBRARY_SOURCE))
  const libraryKept = computed(() => kept.sources.includes(LIBRARY_SOURCE))
  const remoteSites = computed(() => sources.value.filter((id) => id !== LIBRARY_SOURCE))

  // Left out is what goes without saying: the library alone, grouped, every rating.
  function toRouteQuery() {
    const onlyLibrary = (list) => list.length === 1 && list[0] === LIBRARY_SOURCE
    return {
      sources: onlyLibrary(sources.value) && onlyLibrary(kept.sources) ? undefined : sources.value.join(','),
      layout: layout.value === 'grouped' && kept.layout === 'grouped' ? undefined : layout.value,
      ratings: ratingsToParam(ratings.value, kept.ratings),
    }
  }

  // Bring the current route's query in line with the store, replacing (not
  // pushing) the history entry. Other query keys are kept as they are. Only
  // the home route carries ?sources/?layout/?ratings; any other route is left alone.
  function syncRoute() {
    const route = router?.currentRoute.value
    if (route?.name !== HOME_ROUTE) return Promise.resolve()
    const query = { ...route.query }
    const wanted = toRouteQuery()
    let changed = false
    for (const [key, value] of Object.entries(wanted)) {
      const present = Object.prototype.hasOwnProperty.call(query, key)
      if (value === undefined) {
        if (present) {
          delete query[key]
          changed = true
        }
      } else if (query[key] !== value) {
        query[key] = value
        changed = true
      }
    }
    if (!changed) return Promise.resolve()
    return Promise.resolve(router.replace({ query })).catch(() => {})
  }

  // One change made in the picker: to the view on screen, and to what is kept.
  function change(key, shown, keep, stored = JSON.stringify(keep)) {
    if (address.value[key] !== undefined) address.value = { ...address.value, [key]: shown }
    kept[key] = keep
    save({ sources: SOURCES_STORAGE_KEY, layout: LAYOUT_STORAGE_KEY, ratings: RATINGS_STORAGE_KEY }[key], stored)
    return syncRoute()
  }

  // The ratings a booru may show: { safe, sketchy, unsafe }. The search
  // intersects them with the global safety filter.
  function siteRatings(site) {
    return ratings.value[site] || allRatings()
  }

  // Switch one rating of one booru. Its last rating cannot be switched off.
  function toggleRating(site, level) {
    if (!ratedSites().includes(site) || !SAFETY_ORDER.includes(level)) return false
    const current = siteRatings(site)
    const next = { ...current, [level]: !current[level] }
    if (!SAFETY_ORDER.some((key) => next[key])) return false
    const keep = { ...kept.ratings, [site]: next }
    change('ratings', ratingsToParam({ ...ratings.value, [site]: next }, keep) ?? '', keep)
    return true
  }

  // Tick or untick one source. The last ticked source cannot be unticked. Only this
  // tick is kept: the others may be there because an address says so.
  function toggle(sourceId) {
    if (!knownSourceIds().includes(sourceId)) return false
    const ticked = sources.value.includes(sourceId)
    if (ticked && sources.value.length === 1) return false
    const changed = (list) => (ticked ? list.filter((id) => id !== sourceId) : normalizeSources([...list, sourceId]))
    const shown = changed(sources.value)
    const keep = changed(kept.sources)
    change('sources', shown.join(','), keep.length ? keep : shown)
    return true
  }

  function setLayout(mode) {
    if (!LAYOUTS.includes(mode)) return false
    change('layout', mode, mode, mode)
    return true
  }

  // Show what ?sources=a,b, ?layout=interleaved and ?ratings= ask for, and what is kept
  // where the address says nothing (or names no booru we know). The URL is then
  // brought in line.
  function fromRoute(query = {}) {
    address.value = sourcesInAddress(query)
    return syncRoute()
  }

  // The view an address was for is gone.
  function leaveAddress() {
    address.value = {}
  }

  return {
    sources,
    layout,
    ratings,
    siteRatings,
    toggleRating,
    libraryTicked,
    libraryKept,
    remoteSites,
    toggle,
    setLayout,
    fromRoute,
    leaveAddress,
    toRouteQuery,
    syncRoute,
  }
})
