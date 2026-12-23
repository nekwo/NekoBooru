// The boorus saved on the user's account. The account on the instance has the list;
// here it is only kept for minutes, in memory, and gone when somebody signs out
// (background.js) or the browser closes.
;(function installSavedBoorus(root) {
  const { publicBooruAt } = root.NekoBooruBoorus
  const KEPT = 'nekobooruSavedBoorus'
  const KEEP_MS = 3 * 60 * 1000

  async function account() {
    const { instanceUrl, apiToken } = await chrome.storage.sync.get(['instanceUrl', 'apiToken'])
    return { instanceUrl: String(instanceUrl || '').replace(/\/+$/, ''), apiToken: apiToken || '' }
  }

  // { instanceUrl, mayBrowse, boorus: [{ id, title, host, address, state }] }. `mayBrowse` is
  // false for an account without the booru tick, and on an instance from before saved boorus.
  async function saved() {
    const asked = await account()
    const nothing = { instanceUrl: asked.instanceUrl, mayBrowse: false, boorus: [] }
    if (!asked.instanceUrl) return nothing
    const { [KEPT]: kept } = await chrome.storage.session.get(KEPT)
    const age = Date.now() - Number(kept?.at)
    if (kept?.instanceUrl === asked.instanceUrl && age >= 0 && age < KEEP_MS) return kept
    let response
    try {
      response = await NekoAuth.authFetch(`${asked.instanceUrl}/api/boorus`, { cache: 'no-store' })
      if (response.status >= 500) throw new Error(`HTTP ${response.status}`)
    } catch {
      // Not kept: it may be started any moment.
      return { ...nothing, mayBrowse: true }
    }
    const answer = response.ok ? await response.json().catch(() => ({})) : {}
    const found = { ...nothing, at: Date.now(), mayBrowse: response.ok, boorus: listed(answer.boorus) }
    const now = await account()
    // Somebody else signed in meanwhile, or nobody is any more.
    if (now.instanceUrl !== asked.instanceUrl || now.apiToken !== asked.apiToken) return { ...nothing, instanceUrl: now.instanceUrl }
    await chrome.storage.session.set({ [KEPT]: found })
    return found
  }

  function listed(boorus) {
    return (Array.isArray(boorus) ? boorus : []).filter(({ id }) => Number.isSafeInteger(id)).map((booru) => ({
      id: booru.id,
      title: String(booru.title || booru.name || booru.host || ''),
      host: String(booru.host || ''),
      address: publicBooruAt(booru.address)?.address || '',
      state: booru.state,
    }))
  }

  function forget() {
    return chrome.storage.session.remove(KEPT)
  }

  Object.assign(root.NekoBooruBoorus, { saved, forget })
})(globalThis)
