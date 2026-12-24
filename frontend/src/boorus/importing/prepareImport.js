import { booruDisplayNames, booruSearchTag, CATEGORIES, idTagFor, normalizeTagName, SAFETY_ORDER } from '../sites'
import { resolveDanbooruCategories } from './danbooruCategories.js'

// The tags a booru post brings into the library, under the names and
// categories the library gives them.

const LOOKUP_CHUNK = 500
// Sites whose character/copyright spellings are converted to Danbooru's.
const RENAMED_SITES = new Set(['sankaku', 'e621'])
// Sites whose search results carry no tag categories, so imports look them
// up once per run: Gelbooru through the backend, Safebooru through Danbooru.
const CATEGORY_SITES = new Set(['gelbooru', 'safebooru'])
const categoryKey = (site, tag) => `${site}:${tag}`

// The booru's own spelling of a flattened tag (miyu_blue_archive ->
// miyu_(blue_archive)), recovered from its display name. Lookups that talk to
// a booru need this form; the flattened one would not be found.
function rawSpelling(post, tag) {
  return booruSearchTag(tag, post.tagDisplayNames?.[tag] || '')
}

const unique = (values) => [...new Set(values)]
const chunked = (values, size) => Array.from({ length: Math.ceil(values.length / size) },
  (_, index) => values.slice(index * size, (index + 1) * size))

/**
 * The tags, categories and display names one post is imported with, after the
 * run's looked-up categories and Danbooru spellings are applied.
 * `run.categories`: Map<categoryKey(site, flatTag), category>;
 * `run.renames`: Map<flatTag, {from, to, flatTo}>.
 */
export function prepareImport(post, run, options) {
  const tagCategories = { ...(post.tagCategories || {}) }
  const tagDisplayNames = { ...(post.tagDisplayNames || {}) }
  const aliases = []
  let tags = Array.isArray(post.tags) ? [...post.tags] : []

  if (CATEGORY_SITES.has(post.site)) {
    for (const tag of tags) {
      const category = run.categories.get(categoryKey(post.site, tag))
      if (category) tagCategories[tag] = category
    }
  }

  // Applied like useDanbooruNames in browser-extension/site-import/site-import.js:
  // replace in tags, move the category, remember the alias for afterwards.
  if (RENAMED_SITES.has(post.site)) {
    for (const tag of tags) {
      const rename = run.renames.get(tag)
      if (!rename) continue
      if (tagCategories[tag]) {
        tagCategories[rename.flatTo] = tagCategories[tag]
        delete tagCategories[tag]
      }
      delete tagDisplayNames[tag]
      Object.assign(tagDisplayNames, booruDisplayNames([rename.to]))
      aliases.push({ alias: rename.from, target: rename.to })
    }
    tags = unique(tags.map((tag) => run.renames.get(tag)?.flatTo || tag))
  }

  const extraTags = (Array.isArray(options?.extraTags) ? options.extraTags : [])
    .map((tag) => normalizeTagName(tag))
    .filter(Boolean)
  tags = unique([...tags, ...extraTags])
  const idTag = idTagFor(post)
  if (idTag) {
    if (!tags.includes(idTag)) tags.push(idTag)
    tagCategories[idTag] = 'meta'
  }

  const override = SAFETY_ORDER.includes(options?.safetyOverride) ? options.safetyOverride : ''
  return {
    tags,
    tagCategories,
    tagDisplayNames,
    idTag,
    aliases,
    safety: override || post.safety || 'safe',
  }
}

export const newTagLookups = () => ({
  categories: new Map(),
  askedCategories: new Set(),
  renames: new Map(),
  askedNames: new Set(),
})

/** Fills `run` (from newTagLookups()) with what prepareImport() needs to know of these posts' tags. */
export async function lookUpTags(run, posts, { api, danbooruCategories = resolveDanbooruCategories, signal }) {
  await lookupCategories(run, 'gelbooru', posts, async (chunk) => (await api.gelbooruTagCategories(chunk))?.categories)
  await lookupCategories(run, 'safebooru', posts, (chunk) => danbooruCategories(chunk, { signal }))
  await lookupDanbooruNames(run, posts.filter((post) => RENAMED_SITES.has(post.site)), api)
}

// `fetchChunk(rawNames)` -> { raw: category }. Only tags the site left
// general are asked about, each once per run.
async function lookupCategories(run, site, posts, fetchChunk) {
  const flatByRaw = new Map()
  for (const post of posts) {
    if (post.site !== site) continue
    for (const tag of post.tags || []) {
      const key = categoryKey(site, tag)
      const current = post.tagCategories?.[tag]
      if (run.askedCategories.has(key) || (current && current !== 'general')) continue
      run.askedCategories.add(key)
      flatByRaw.set(rawSpelling(post, tag), tag)
    }
  }
  for (const chunk of chunked([...flatByRaw.keys()], LOOKUP_CHUNK)) {
    try {
      const categories = await fetchChunk(chunk)
      for (const [raw, category] of Object.entries(categories || {})) {
        const flat = flatByRaw.get(raw)
        if (flat && CATEGORIES.has(category)) run.categories.set(categoryKey(site, flat), category)
      }
    } catch {
      // Categories are a courtesy: the tags import as general.
    }
  }
}

async function lookupDanbooruNames(run, posts, api) {
  const flatByRaw = new Map()
  const tagCategories = {}
  for (const post of posts) {
    for (const tag of post.tags || []) {
      const category = post.tagCategories?.[tag]
      if (run.askedNames.has(tag) || (category !== 'character' && category !== 'copyright')) continue
      run.askedNames.add(tag)
      const raw = rawSpelling(post, tag)
      flatByRaw.set(raw, tag)
      tagCategories[raw] = category
    }
  }
  for (const chunk of chunked([...flatByRaw.keys()], LOOKUP_CHUNK)) {
    const chunkCategories = Object.fromEntries(chunk.map((raw) => [raw, tagCategories[raw]]))
    try {
      const data = await api.danbooruNames(chunk, chunkCategories)
      for (const [from, to] of Object.entries(data?.renames || {})) {
        const flat = flatByRaw.get(from)
        const flatTo = normalizeTagName(to)
        if (flat && flatTo && flatTo !== flat) run.renames.set(flat, { from, to, flatTo })
      }
    } catch {
      // Best effort, as in the extension: the source spelling is kept.
    }
  }
}
