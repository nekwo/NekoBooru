// A post's tags as people read them: grouped by kind, in Danbooru's sidebar order.

// Danbooru's display labels: the app stores "meta" and "general", which read as
// "Metadata" and "Tag".
const CATEGORY_ORDER = [
  { category: 'artist', label: 'Artist' },
  { category: 'character', label: 'Character' },
  { category: 'copyright', label: 'Copyright' },
  // Not a Danbooru category: social handles, e.g. the tweet username the
  // browser extension saves.
  { category: 'user', label: 'User' },
  { category: 'meta', label: 'Metadata' },
  { category: 'general', label: 'Tag' },
]
const FALLBACK_COLOR = '#0075f8'

/** [{ category, label, color, tags }] of tags given as names or as { name, category, color or categoryColor }. */
export function groupTags(list) {
  const byCategory = new Map()
  for (const raw of list) {
    const tag = typeof raw === 'string' ? { name: raw } : raw
    if (!tag?.name) continue
    const category = tag.category || 'general'
    if (!byCategory.has(category)) byCategory.set(category, [])
    byCategory.get(category).push(tag)
  }

  // Known categories first in Danbooru order, then anything custom the user added.
  const known = CATEGORY_ORDER.map((entry) => entry.category)
  const extra = [...byCategory.keys()]
    .filter((category) => !known.includes(category))
    .sort()
    .map((category) => ({ category, label: category.replace(/[_-]+/g, ' ') }))

  return [...CATEGORY_ORDER, ...extra]
    .filter((entry) => byCategory.get(entry.category)?.length)
    .map((entry) => {
      const tags = byCategory.get(entry.category)
      const colored = tags.find((tag) => tag.categoryColor || tag.color)
      return {
        category: entry.category,
        label: entry.label,
        color: colored?.categoryColor || colored?.color || FALLBACK_COLOR,
        tags: [...tags].sort((a, b) => a.name.localeCompare(b.name)),
      }
    })
}

// Prefer the spelling the tagger reported, e.g. "miyu (blue archive)" for the
// stored "miyu_blue_archive"; fall back to the readable flattened name.
export function tagLabel(tag) {
  return tag?.displayName || String(tag?.name || '').replace(/_/g, ' ')
}
