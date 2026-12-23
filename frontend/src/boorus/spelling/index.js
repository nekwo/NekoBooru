// What a tag or a search is called on each booru, and opening that search there.
// This folder's door: the rest of the package imports from here only.
export { createBooruSpeller } from './booruSpelling.js'
export { cachedNameResolver, danbooruExpansions, joinNotes, librarySpellingResolver, mapPlainTerms, qualifierOf, qualifierVariants, resolveE621Name } from './e621Names.js'
export { e621SearchUrl, openE621Search } from './e621Search.js'
export { parseQuery } from './queryTerms.js'
export { singlePlainTag, translateQuery } from './queryTranslation.js'
export { openSankakuSearch, sankakuFallbackUrl } from './sankakuSearch.js'
export { searchTerms } from './searchTerms.js'
