// The address of a NekoBooru's public page, https://<host>/b/<name>, read from the
// address of a tab or of a saved booru. For the page's own buttons, the service worker
// and the import page. The first part of the folder's door, NekoBooruBoorus.
;(function installPublicBooru(root) {
  // `post`: the id of the post the page has open, or ''.
  function publicBooruAt(raw) {
    let url
    try {
      url = new URL(raw)
    } catch {
      return null
    }
    const name = url.pathname.match(/^\/b\/([a-z0-9-]{3,40})\/?$/)?.[1]
    if (!name || !/^https?:$/.test(url.protocol)) return null
    const post = url.searchParams.get('post') || ''
    return {
      address: `${url.origin}/b/${name}`,
      origin: url.origin,
      host: url.host,
      name,
      post: /^\d{1,15}$/.test(post) ? post : '',
    }
  }

  root.NekoBooruBoorus = { publicBooruAt }
})(globalThis)
