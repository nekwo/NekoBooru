// The lookup itself is owned by the browser extension, a plain script that is read off globalThis.
import '../../../browser-extension/shared/tag-lookup.js'

export const { createTagLookup, keepChosen } = globalThis.NekoBooruTagLookup

// The booru's post count, abbreviated so it cannot pass for a count of the library's posts.
export function booruCount(tag) {
  const value = Number(tag.remoteCount) || 0
  if (value >= 1000000) return `${tag.source} ${(value / 1000000).toFixed(1)}M`
  if (value >= 1000) return `${tag.source} ${(value / 1000).toFixed(1)}k`
  return `${tag.source} ${value}`
}
