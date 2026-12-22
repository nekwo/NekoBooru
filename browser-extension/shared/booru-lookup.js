// Asking a booru from the service worker, which has the extension's host
// permissions: a post's own tags for the upload popup, and plain JSON calls.
;(function installBooruLookup(root) {
  const {
    detectBooruPost, resultFromScrape, scrapeBooruTagsFromPage, parseGelbooruTagTypeXml, applyGelbooruTagTypes,
  } = root.NekoBooruBooruTags

  // Read the booru post the download came from, so its own tags - already split
  // into artist/character/copyright/meta - come across instead of being guessed
  // again locally.
  async function collectBooruTags(pageUrl, tabId) {
    const site = detectBooruPost(pageUrl)
    if (!site) return null
    const context = { siteId: site.siteId, label: site.label }

    if (site.preferApi) {
      try {
        const fromApi = site.parse(await fetchBooruJson(site.apiUrl), context)
        if (fromApi) return fromApi
      } catch {
        // Hidden from anonymous requests; the open tab may still list the tags.
      }
      return resultFromScrape(await scrapeBooruTagsFromTab(tabId), context)
    }

    // The open tab first: no request, no rate limit, and the only route that
    // works on Gelbooru, whose API wants credentials we do not ask for.
    const fromDom = resultFromScrape(await scrapeBooruTagsFromTab(tabId), context)
    if (fromDom) return fromDom
    if (!site.apiUsable) return null

    const payload = await fetchBooruJson(site.apiUrl)
    const result = site.parse(payload, context)
    if (result && site.siteId === 'gelbooru') await enrichGelbooruTagTypes(site, result)
    return result
  }

  async function scrapeBooruTagsFromTab(tabId) {
    const id = Number(tabId)
    if (!Number.isInteger(id) || id < 0 || !chrome.scripting) return null
    try {
      const [injected] = await chrome.scripting.executeScript({
        target: { tabId: id },
        func: scrapeBooruTagsFromPage,
      })
      return injected?.result || null
    } catch {
      // Tab closed, navigated away, or a page the extension may not touch.
      return null
    }
  }

  // Danbooru sits behind Cloudflare, which at times challenges a whole network.
  // Passing the check in a tab leaves a cf_clearance cookie that only counts if
  // the request carries it, so donmai.us calls send cookies; the rest stay
  // anonymous.
  function booruFetchCredentials(url) {
    try {
      return /(^|\.)donmai\.us$/.test(new URL(url).hostname) ? 'include' : 'omit'
    } catch {
      return 'omit'
    }
  }

  async function fetchBooruJson(url) {
    const response = await fetch(url, { credentials: booruFetchCredentials(url) })
    if (!response.ok) throw new Error(`HTTP ${response.status}`)
    return response.json()
  }

  // Gelbooru-family post APIs return one flat tag string, so the categories need
  // a second call. Safebooru ignores json=1 there and answers XML.
  async function enrichGelbooruTagTypes(site, result) {
    if (!result?.tags?.length) return result
    const url = site.apiUrl
      .replace('s=post', 's=tag')
      .replace(/&id=\d+/, `&limit=${result.tags.length}&names=${encodeURIComponent(result.tags.join(' '))}`)
    try {
      const response = await fetch(url, { credentials: 'omit' })
      if (!response.ok) return result
      const body = (await response.text()).trim()
      const rows = body.startsWith('<') ? parseGelbooruTagTypeXml(body) : JSON.parse(body)
      return applyGelbooruTagTypes(result, rows)
    } catch {
      // Categories are a bonus; the tags themselves are already worth importing.
      return result
    }
  }

  root.NekoBooruBooruLookup = { collectBooruTags, fetchBooruJson }
})(globalThis)
