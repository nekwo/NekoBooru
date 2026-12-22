// Service worker: the Danbooru copyright tag for a show trace.moe matched.

// A trace.moe match names its show, not a tag. Find the copyright tag Danbooru
// files it under: each spelling exactly first (aliases resolve, so the English
// title finds a romaji-named tag), then as a prefix for titles long enough not
// to sweep in unrelated shows. Stops at the first hit.
async function lookupTraceMoeSeries(titles) {
  const candidates = traceMoeTagCandidates(Array.isArray(titles) ? titles : []).slice(0, 6)
  for (const candidate of candidates) {
    const patterns = candidate.length >= 8 ? [candidate, `${candidate}*`] : [candidate]
    for (const pattern of patterns) {
      const params = new URLSearchParams({
        'search[name_or_alias_matches]': pattern,
        'search[category]': '3',
        'search[order]': 'count',
        limit: '10',
        only: 'name,category,post_count,is_deprecated',
      })
      let rows = []
      try {
        rows = await NekoBooruBooruLookup.fetchBooruJson(`https://danbooru.donmai.us/tags.json?${params}`)
      } catch {
        continue
      }
      const tag = pickDanbooruCopyright(rows)
      if (tag) return { tag, source: 'danbooru', matched: candidate }
    }
  }
  return { tag: '', source: '', candidates }
}
