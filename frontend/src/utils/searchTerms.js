import { parseQuery } from '../remote/queryTranslation.js'

// A name typed the way it is displayed, "thomas (aoakumasan)", is one tag: the
// bracketed words belong to the name before them, not to a second search term.
const GROUP = /^\([^()]{2,}\)$/
const OPEN_GROUP = /^\([^()]+$/

function takesQualifier(term) {
  if (!term || term.toUpperCase() === 'OR') return false
  return parseQuery(term)[0]?.kind !== 'meta'
}

/**
 * The search box's text as a list of terms, "miyu (blue archive)" joined to
 * "miyu_(blue_archive)". `typing` also joins a last group not closed yet, for
 * autocomplete. A one-character group stays its own term: "(9)" is a tag.
 */
export function searchTerms(text, { typing = false } = {}) {
  const words = String(text ?? '').split(/\s+/).filter(Boolean)
  const terms = []
  for (let i = 0; i < words.length; i += 1) {
    if (words[i].startsWith('(') && takesQualifier(terms[terms.length - 1])) {
      let end = i
      while (end < words.length - 1 && !words[end].includes(')')) end += 1
      const group = words.slice(i, end + 1)
      const joined = group.join('_')
      const complete = GROUP.test(joined) || (typing && OPEN_GROUP.test(joined))
      if (complete && !group.some((word) => word.toUpperCase() === 'OR')) {
        terms[terms.length - 1] += `_${joined}`
        i = end
        continue
      }
    }
    terms.push(words[i])
  }
  return terms
}
