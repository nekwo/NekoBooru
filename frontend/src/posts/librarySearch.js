// The library search as the home grid asks for it: the choices this browser
// remembers, and the address of one page of results. It lives below the grid so
// the app can send the first page's request while the grid's code still loads.

export const PER_PAGE_OPTIONS = [24, 42, 60, 100, 200, 500]
// "Default" in the per-page dropdown (offered while booru search is on): the
// library shows DEFAULT_PER_PAGE and every booru its own page size. It is
// also what an unset or unknown choice means, so the library still gets 42.
export const PER_PAGE_DEFAULT = 'default'
export const DEFAULT_PER_PAGE = 42
export const DEFAULT_SORT = { sort: 'date', order: 'desc' }
const SAFETY_FILTER_KEY = 'safetyFilter'
const PER_PAGE_KEY = 'postsPerPage'

const defaultSafety = { safe: true, sketchy: true, unsafe: true }

// Load safety filter from localStorage or default to all enabled
export function loadSafetyFilter() {
  try {
    const saved = localStorage.getItem(SAFETY_FILTER_KEY)
    if (saved) {
      const parsed = JSON.parse(saved)
      // Validate it's an object with the expected properties
      if (typeof parsed === 'object' && 'safe' in parsed) {
        return parsed
      }
    }
  } catch (e) {
    // Invalid JSON, use default
  }
  return { ...defaultSafety }
}

export function saveSafetyFilter(filter) {
  localStorage.setItem(SAFETY_FILTER_KEY, JSON.stringify(filter))
}

export function normalizePerPage(value) {
  const parsed = Number.parseInt(value, 10)
  return PER_PAGE_OPTIONS.includes(parsed) ? parsed : PER_PAGE_DEFAULT
}

export function loadPerPage() {
  try {
    return normalizePerPage(localStorage.getItem(PER_PAGE_KEY))
  } catch {
    return PER_PAGE_DEFAULT
  }
}

export function savePerPage(value) {
  localStorage.setItem(PER_PAGE_KEY, String(value))
}

export function libraryPerPage(value) {
  return value === PER_PAGE_DEFAULT ? DEFAULT_PER_PAGE : value
}

export function pageNumber(value) {
  return parseInt(value) || 1
}

// What was typed, minus the unchecked ratings.
export function queryWithSafety(query, { safe, sketchy, unsafe }) {
  const exclusions = []
  if (!safe) exclusions.push('-safety:safe')
  if (!sketchy) exclusions.push('-safety:sketchy')
  if (!unsafe) exclusions.push('-safety:unsafe')
  return [query, ...exclusions].filter(Boolean).join(' ')
}

// Whose posts are searched: '' for everyone's you may see, or one of these. The
// address and the server both call it `library`, and leave it out for everyone's.
export const MY_LIBRARY = 'mine'
export const libraryOf = (username) => `user:${username}`

export function normalizeLibrary(value) {
  return typeof value === 'string' && (value === MY_LIBRARY || /^user:./.test(value)) ? value : ''
}

export function libraryPageUrl({ query, page, limit, sort, order, library }) {
  const url = `/api/posts?q=${encodeURIComponent(query)}&page=${page}&limit=${limit}&sort=${sort}&order=${order}`
  return library ? `${url}&library=${encodeURIComponent(library)}` : url
}

export function postUrl(id) {
  return `/api/posts/${id}`
}

// The page the grid asks for first when it opens on this address.
export function openingPageUrl(routeQuery) {
  return libraryPageUrl({
    query: queryWithSafety(routeQuery.q || '', loadSafetyFilter()),
    page: routeQuery.page ? pageNumber(routeQuery.page) : 1,
    limit: libraryPerPage(routeQuery.limit ? normalizePerPage(routeQuery.limit) : loadPerPage()),
    ...DEFAULT_SORT,
    library: normalizeLibrary(routeQuery.library),
  })
}
