;(function installSiteImportNekobooru(root) {
  // Importing a post from another NekoBooru's public booru: what the button may ask for,
  // and what is believed of the post. Part of globalThis.NekoBooruSiteImport (see
  // site-import-core.js).
  const { normalizeTag, IMPORT_CATEGORIES, importDimension } = root.NekoBooruSiteImportShared || require('./site-import-shared.js')
  const { SAFETY_ORDER } = root.NekoBooruImportRules || require('../shared/booru-import-rules.js')
  const { publicBooruAt } = root.NekoBooruBoorus || (require('../boorus/public-booru.js'), root.NekoBooruBoorus)

  // The post open in the tab; the page says no more than that a button was clicked.
  function nekobooruImportJob(raw, senderUrl) {
    const page = publicBooruAt(senderUrl)
    if (!page?.post || String(raw?.postId) !== page.post) throw new Error('Open a post of a public booru first.')
    return {
      kind: 'nekobooru',
      postId: page.post,
      title: `${page.host} #${page.post}`,
      siteLabel: page.host,
      address: page.address,
      canonicalUrl: `${page.address}?post=${page.post}`,
    }
  }

  // The file, tags and rating of a published post. Every field is another server's word:
  // its text is cut to a length, an unknown rating counts as unsafe.
  function nekobooruMedia(job, post) {
    const tags = []
    const tagCategories = {}
    const tagDisplayNames = {}
    for (const entry of Array.isArray(post?.tags) ? post.tags.slice(0, 500) : []) {
      const tag = normalizeTag(String(entry?.name || '').slice(0, 200))
      if (!tag || tags.includes(tag) || ['__proto__', 'constructor', 'prototype'].includes(tag)) continue
      tags.push(tag)
      if (IMPORT_CATEGORIES.has(entry.category)) tagCategories[tag] = entry.category
      if (typeof entry.displayName === 'string' && entry.displayName) tagDisplayNames[tag] = entry.displayName.slice(0, 200)
    }
    return {
      type: 'image',
      index: 0,
      label: job.title,
      width: importDimension(post?.width),
      height: importDimension(post?.height),
      source: typeof post?.source === 'string' && /^https?:\/\/\S{1,2000}$/i.test(post.source) ? post.source : job.canonicalUrl,
      tags,
      tagCategories,
      tagDisplayNames,
      safety: SAFETY_ORDER.includes(post?.rating) ? post.rating : 'unsafe',
    }
  }

  // The original's address, which can only be a public one of the same server.
  function nekobooruFileUrl(job, post) {
    const { origin } = new URL(job.address)
    let url = null
    try {
      url = new URL(String(post?.fileUrl || ''), origin)
    } catch { /* refused below */ }
    if (url?.origin !== origin || !url.pathname.startsWith('/api/public/')) {
      throw new Error(`${job.siteLabel} did not name a file of its own.`)
    }
    return url.href
  }

  const api = { nekobooruImportJob, nekobooruMedia, nekobooruFileUrl }
  root.NekoBooruSiteImportNekobooru = api
  if (typeof module !== 'undefined' && module.exports) module.exports = api
})(typeof globalThis !== 'undefined' ? globalThis : this)
