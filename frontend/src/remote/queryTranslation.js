import { SAFETY_ORDER } from './types.js'

// Turns the home view's library query into each booru's search string
// (section 3.3 of docs/booru-search-plan.md). Plain tags go everywhere as
// typed; NekoBooru's rating checkboxes, sort and filters are translated where
// a site understands them, and everything else is reported as ignored so the
// section header can say so. Pure: no requests, no state.

export const DANBOORU_META = ['id', 'user', 'score', 'favcount', 'width', 'height', 'mpixels', 'ratio', 'filesize', 'filetype', 'source', 'parent', 'child', 'status', 'date', 'age', 'order', 'rating', 'pool', 'approver', 'tagcount', 'duration', 'md5']
export const SANKAKU_META = ['id', 'user', 'score', 'width', 'height', 'source', 'parent', 'rating', 'date', 'md5', 'file_type', 'threshold']
export const GELBOORU_META = ['id', 'user', 'score', 'width', 'height', 'source', 'parent', 'rating', 'sort', 'md5', 'status']

// Filters only the library understands (backend/app/library/query.py
// FILTER_KEYS minus the ones translated below). Their local meaning would be
// wrong on a booru even where the booru has a metatag of the same name.
const NEKOBOORU_ONLY = new Set(['sha256', 'fav', 'favorite', 'pool', 'type', 'sort'])
const NEKOBOORU_FILTERS = new Set(['rating', 'safety', 'width', 'height', 'hash', 'md5', ...NEKOBOORU_ONLY])

// A token is a metatag when its key is one some side understands; anything
// else with a colon ('re:zero_...', ':d') is a tag, as in the library search.
const KNOWN_META = new Set([...NEKOBOORU_FILTERS, ...DANBOORU_META, ...SANKAKU_META, ...GELBOORU_META])

const SITE_META = {
  danbooru: new Set(DANBOORU_META),
  e621: new Set(DANBOORU_META),
  sankaku: new Set(SANKAKU_META),
  gelbooru: new Set(GELBOORU_META),
  safebooru: new Set(GELBOORU_META),
}

// The site's rating values for each NekoBooru safety, in the site's terms.
const RATING_VALUES = {
  danbooru: { safe: ['g'], sketchy: ['s', 'q'], unsafe: ['e'] },
  e621: { safe: ['s'], sketchy: ['q'], unsafe: ['e'] },
  sankaku: { safe: ['s'], sketchy: ['q'], unsafe: ['e'] },
  gelbooru: { safe: ['general'], sketchy: ['sensitive', 'questionable'], unsafe: ['explicit'] },
  safebooru: { safe: ['general'], sketchy: ['questionable'], unsafe: ['explicit'] },
}

// Rating words every site's users might type, beyond the site's own letters.
const RATING_WORDS = {
  safe: 'safe', sketchy: 'sketchy', unsafe: 'unsafe',
  general: 'safe', sensitive: 'sketchy', questionable: 'sketchy', explicit: 'unsafe',
  g: 'safe', q: 'sketchy', e: 'unsafe',
}
// 's' is "sensitive" on Danbooru and Gelbooru but "safe" on e621, Sankaku and Safebooru.
const RATING_S = { danbooru: 'sketchy', e621: 'safe', sankaku: 'safe', gelbooru: 'sketchy', safebooru: 'safe' }

const SORT_TERMS = {
  danbooru: { asc: 'order:id', sizeDesc: 'order:filesize', sizeAsc: 'order:filesize_asc' },
  e621: { asc: 'order:id', sizeDesc: 'order:filesize', sizeAsc: 'order:filesize_asc' },
  gelbooru: { asc: 'sort:id:asc', sizeDesc: null, sizeAsc: null },
  safebooru: { asc: 'sort:id:asc', sizeDesc: null, sizeAsc: null },
  sankaku: { asc: null, sizeDesc: null, sizeAsc: null },
}

// The metatags each site's `~` takes. Danbooru's covers every condition;
// e621's skips the few its search does not read with a prefix. `order` is not
// a condition, and the other sites have no `~`.
const OR_META = {
  danbooru: new Set(DANBOORU_META.filter((key) => key !== 'order')),
  e621: new Set(DANBOORU_META.filter((key) => !['order', 'md5', 'child', 'status'].includes(key))),
}
export const DANBOORU_TERM_LIMIT = 2
// Sankaku answers more than four terms from an anonymous caller with HTTP 429
// code snackbar__anonymous_tags-limit (verified 2026-10-13).
export const SANKAKU_TERM_LIMIT = 4
// Anonymous term budgets: rating, order and other metatags count like tags.
const TERM_LIMITS = {
  danbooru: { limit: DANBOORU_TERM_LIMIT, label: 'Danbooru' },
  sankaku: { limit: SANKAKU_TERM_LIMIT, label: 'Sankaku' },
}

const OPS = ['>=', '<=', '>', '<']
const BARE_HASH = /^(?:[0-9a-f]{32}|[0-9a-f]{64})$/i
const MD5 = /^[0-9a-f]{32}$/i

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

// One rating value (or comma list) -> the NekoBooru safeties it names, or
// null when any part is not a rating this site understands.
function safetiesFor(site, value) {
  const found = new Set()
  for (const part of String(value).toLowerCase().split(',')) {
    const safety = part === 's' ? RATING_S[site] : RATING_WORDS[part]
    if (!safety) return null
    found.add(safety)
  }
  return found.size ? found : null
}

function ratingTerms(site, allowed) {
  if (SAFETY_ORDER.every((safety) => allowed.has(safety))) return []
  const values = RATING_VALUES[site]
  if (site === 'danbooru') {
    const letters = SAFETY_ORDER.filter((safety) => allowed.has(safety)).flatMap((safety) => values[safety])
    return letters.length ? [`rating:${letters.join(',')}`] : []
  }
  if (site === 'sankaku') {
    // Every term counts against the anonymous budget: one rating:x for a
    // single allowed value says what two -rating:y would.
    const kept = SAFETY_ORDER.filter((safety) => allowed.has(safety)).flatMap((safety) => values[safety])
    if (kept.length === 1) return [`rating:${kept[0]}`]
  }
  return SAFETY_ORDER.filter((safety) => !allowed.has(safety)).flatMap((safety) => values[safety].map((value) => `-rating:${value}`))
}

// -> { term: string|null, ignored: string|null }
function sortTerm(site, sort, order) {
  const table = SORT_TERMS[site]
  if (sort === 'size') {
    const term = order === 'asc' ? table.sizeAsc : table.sizeDesc
    return term ? { term, ignored: null } : { term: null, ignored: 'size sorting' }
  }
  if (order !== 'asc') return { term: null, ignored: null }
  return table.asc ? { term: table.asc, ignored: null } : { term: null, ignored: 'oldest-first' }
}

// The single plain tag a query consists of, lower-cased; null for anything
// else (several terms, a negation, a metatag, a wildcard). Per-tag post
// counts (e621's tags.json, Sankaku's tag rows) estimate only this case.
export function singlePlainTag(q) {
  const tokens = parseQuery(q)
  if (tokens.length !== 1 || tokens[0].kind !== 'tag') return null
  const tag = tokens[0].value.toLowerCase()
  return tag.includes('*') ? null : tag
}

function metaTerm(token) {
  return `${token.negated ? '-' : ''}${token.key}:${token.op}${token.value}`
}

function hashTerm(token) {
  if (!MD5.test(token.value) || token.op) return null
  return `${token.negated ? '-' : ''}md5:${token.value.toLowerCase()}`
}

// One member of an OR group in the site's words, without the `~`; null when
// the site cannot say it inside an OR.
function orMember(site, token) {
  // e621 reads `~cat*` as a tag with that very name.
  if (token.kind === 'or') return site === 'e621' && token.value.includes('*') ? null : [token.value]
  if (token.key === 'safety' || token.key === 'rating') {
    const named = token.op ? null : safetiesFor(site, token.value)
    if (!named) return null
    const values = SAFETY_ORDER.filter((safety) => named.has(safety)).flatMap((safety) => RATING_VALUES[site][safety])
    // Danbooru takes a list, which its term limit counts once.
    return site === 'danbooru' ? [`rating:${values.join(',')}`] : values.map((value) => `rating:${value}`)
  }
  const hash = token.key === 'md5' || token.key === 'hash'
  if (NEKOBOORU_ONLY.has(token.key) || !OR_META[site].has(hash ? 'md5' : token.key)) return null
  const term = hash ? hashTerm(token) : metaTerm(token)
  return term && [term]
}

// The `~` terms for one OR group, or null when the site cannot express all of
// it: sending only some members would hide posts the others match.
function orGroupTerms(site, members) {
  if (!OR_META[site]) return null
  const terms = members.map((token) => orMember(site, token))
  return terms.includes(null) ? null : terms.flat().map((term) => `~${term}`)
}

// The safeties an OR group of ratings alone allows, which every site can say
// through its rating terms; null for any other group.
function orGroupSafeties(site, members) {
  const named = members.map((token) => (
    (token.key === 'safety' || token.key === 'rating') && !token.op ? safetiesFor(site, token.value) : null))
  return named.includes(null) ? null : new Set(named.flatMap((safeties) => [...safeties]))
}

/**
 * translateQuery(site, q, options)
 *   -> { tags: string, terms: string[], ignored: string[], clientSafetyFilter: boolean, note: string|null, nothingLeft: boolean }
 *
 * `nothingLeft`: the site can use no part of what was asked for, so it would answer with unrelated posts.
 *
 * `options` = { safety: { safe, sketchy, unsafe }, sort: 'date'|'id'|'size', order: 'asc'|'desc' };
 * missing safety keys count as ticked. `q` must not carry the -safety:
 * exclusions the home view adds for the library request.
 */
export function translateQuery(site, q, options = {}) {
  if (!SITE_META[site]) throw new Error(`Unknown booru site: ${site}`)
  const checkboxes = options.safety || {}
  const allowed = new Set(SAFETY_ORDER.filter((safety) => checkboxes[safety] !== false))
  const meta = SITE_META[site]
  const ignored = []
  const plain = []
  const negations = []
  const loose = [] // the query's own ~terms, one OR group to the site
  const groups = [loose]
  const others = []

  const tokens = parseQuery(q)
  const groupsDone = new Set()
  for (const token of tokens) {
    if (token.group) {
      if (groupsDone.has(token.group)) continue
      groupsDone.add(token.group)
      const members = tokens.filter((member) => member.group === token.group)
      const safeties = orGroupSafeties(site, members)
      const groupTerms = safeties ? [] : orGroupTerms(site, members)
      if (safeties) for (const safety of SAFETY_ORDER) if (!safeties.has(safety)) allowed.delete(safety)
      if (groupTerms) groups.push(groupTerms)
      else ignored.push(...members.map((member) => member.raw))
    } else if (token.kind === 'tag') plain.push(token.raw)
    else if (token.kind === 'neg') negations.push(token.raw)
    else if (token.kind === 'or') {
      if (OR_META[site]) loose.push(`~${token.value}`)
      else ignored.push(token.raw)
    } else if (token.key === 'safety' || token.key === 'rating') {
      const named = safetiesFor(site, token.value)
      if (!named || token.op) ignored.push(token.raw)
      else for (const safety of SAFETY_ORDER) {
        if (token.negated ? named.has(safety) : !named.has(safety)) allowed.delete(safety)
      }
    } else if (token.key === 'md5' || token.key === 'hash') {
      const term = hashTerm(token)
      if (term) others.push(term)
      else ignored.push(token.raw)
    } else if (token.key === 'width' || token.key === 'height') {
      others.push(metaTerm(token))
    } else if (NEKOBOORU_ONLY.has(token.key) || !meta.has(token.key)) {
      ignored.push(token.raw)
    } else {
      others.push(metaTerm(token))
    }
  }

  if (site === 'e621' && loose.some((term) => term.includes('*'))) ignored.push(...loose.splice(0))

  const rating = ratingTerms(site, allowed)
  const sorting = sortTerm(site, options.sort || 'date', options.order || 'desc')
  if (sorting.ignored) ignored.push(sorting.ignored)
  // Fixed priority, which is also the term budgets' cut order. An OR group is
  // one entry: some of its members alone would hide posts the others match.
  const single = (list) => [...new Set(list)].map((term) => [term])
  const orTerms = groups.filter((group) => group.length).map((group) => [...new Set(group)])
  const entries = [
    ...single([...plain, ...negations]),
    // A site reads all ~terms side by side as one group, so several need
    // brackets. e621 documents `( ~a ~b )`, spaces included; two groups never
    // fit Danbooru's limit, so there the second is cut below.
    ...(site === 'e621' && orTerms.length > 1 ? orTerms.map((group) => [`( ${group.join(' ')} )`]) : orTerms),
    ...single([...rating, ...(sorting.term ? [sorting.term] : []), ...others]),
  ]
  const budget = TERM_LIMITS[site]
  const terms = []
  const cut = []
  for (const entry of entries) {
    const fits = !budget || terms.length + entry.length <= budget.limit
    ;(fits ? terms : cut).push(...entry)
  }
  let note = null
  if (cut.length) {
    ignored.push(...cut)
    note = `${budget.label} allows ${budget.limit} search terms without an account; ignored: ${cut.join(', ')}`
  }
  // Ratings and sorting narrow or order a search, they are not one.
  const asked = tokens.some((token) => !['sort', 'rating', 'safety'].includes(token.key))
  const sent = new Set(terms)
  const nothingLeft = asked && ![...plain, ...negations, ...others].some((term) => sent.has(term))
    && !terms.some((term) => term.startsWith('~') || term.startsWith('( '))
  return { tags: terms.join(' '), terms, ignored, clientSafetyFilter: true, note, nothingLeft }
}
