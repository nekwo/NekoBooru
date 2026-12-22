// A search as the library understands it, split into its terms. Light on purpose:
// the search box needs it on every page; saying it in a booru's words
// (queryTranslation.js) is only downloaded with the boorus.

export const DANBOORU_META = ['id', 'user', 'score', 'favcount', 'width', 'height', 'mpixels', 'ratio', 'filesize', 'filetype', 'source', 'parent', 'child', 'status', 'date', 'age', 'order', 'rating', 'pool', 'approver', 'tagcount', 'duration', 'md5']
export const SANKAKU_META = ['id', 'user', 'score', 'width', 'height', 'source', 'parent', 'rating', 'date', 'md5', 'file_type', 'threshold']
export const GELBOORU_META = ['id', 'user', 'score', 'width', 'height', 'source', 'parent', 'rating', 'sort', 'md5', 'status']

// Filters only the library understands (backend/app/library/query.py
// FILTER_KEYS minus the ones queryTranslation.js translates). Their local meaning would be
// wrong on a booru even where the booru has a metatag of the same name.
export const NEKOBOORU_ONLY = new Set(['sha256', 'fav', 'favorite', 'pool', 'type', 'sort'])
const NEKOBOORU_FILTERS = new Set(['rating', 'safety', 'width', 'height', 'hash', 'md5', ...NEKOBOORU_ONLY])

// A token is a metatag when its key is one some side understands; anything
// else with a colon ('re:zero_...', ':d') is a tag, as in the library search.
const KNOWN_META = new Set([...NEKOBOORU_FILTERS, ...DANBOORU_META, ...SANKAKU_META, ...GELBOORU_META])

const OPS = ['>=', '<=', '>', '<']
const BARE_HASH = /^(?:[0-9a-f]{32}|[0-9a-f]{64})$/i

function parseMeta(body) {
  const colon = body.indexOf(':')
  if (colon <= 0) return null
  const key = body.slice(0, colon).toLowerCase()
  if (!KNOWN_META.has(key)) return null
  let value = body.slice(colon + 1)
  const op = OPS.find((candidate) => value.startsWith(candidate)) || ''
  value = value.slice(op.length)
  return { key, op, value }
}

/**
 * Tokenises a library query on whitespace.
 * -> [{ kind: 'tag'|'neg'|'or'|'meta', value, key?, op?, negated?, raw }]
 *
 * `meta` is `key:value` for a key some side understands, with `op` one of
 * '' '>' '>=' '<' '<=' and `negated` for `-key:value`. A bare 32/64-digit hex
 * string is a `hash` meta, as in the library search. `or` is `~tag`, or a tag
 * joined by the library's `a OR b` keyword; the keyword itself is dropped.
 *
 * Every term an OR joins, filters included, carries the same `group` number.
 * As in the library, a negated term stands alone on either side of an OR, and
 * `sort:` filters nothing, so OR reaches past it.
 */
export function parseQuery(q) {
  const parts = String(q ?? '').split(/\s+/).filter(Boolean)
  const tokens = []
  let last = null // the term an OR would join, null after a negated one
  let joining = false
  let groups = 0
  for (let i = 0; i < parts.length; i += 1) {
    const raw = parts[i]
    if (raw.toUpperCase() === 'OR' && i > 0 && i < parts.length - 1) {
      joining = Boolean(last)
      continue
    }
    let token
    if (raw.startsWith('-') && raw.length > 1) {
      const meta = parseMeta(raw.slice(1))
      token = meta ? { kind: 'meta', ...meta, negated: true, raw } : { kind: 'neg', value: raw.slice(1), raw }
    } else if (raw.startsWith('~') && raw.length > 1) {
      token = { kind: 'or', value: raw.slice(1), raw }
    } else if (BARE_HASH.test(raw)) {
      token = { kind: 'meta', key: 'hash', op: '', value: raw, negated: false, raw }
    } else {
      const meta = parseMeta(raw)
      token = meta ? { kind: 'meta', ...meta, negated: false, raw } : { kind: 'tag', value: raw, raw }
    }
    tokens.push(token)
    if (token.key === 'sort') continue
    const negated = token.kind === 'neg' || token.negated
    if (joining && !negated) {
      if (!last.group) last.group = groups += 1
      token.group = last.group
      for (const member of [last, token]) if (member.kind === 'tag') member.kind = 'or'
    }
    last = negated ? null : token
    joining = false
  }
  return tokens
}
