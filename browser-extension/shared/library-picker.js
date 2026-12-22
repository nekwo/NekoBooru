// "Add to: My library / Server library" on the extension's pages, or the notice that
// everyone sees what you add. What the account may do comes from the instance
// (GET /api/auth/me) and is kept for a while, so a click never waits for it; the
// rule and the words are server-library.js's.
;(function installLibraryPicker(root) {
  const rules = root.NekoBooruServerLibrary
  const KEPT = 'nekobooruAccount'
  const WANTED = 'uploadLibrary'
  const KEEP_MS = 10 * 60 * 1000

  // The part of /me that is needed here, or null when the instance does not say.
  // A field an older server lacks stays missing.
  async function accountOn(instanceUrl) {
    const { [KEPT]: kept } = await chrome.storage.local.get(KEPT)
    const age = Date.now() - Number(kept?.at)
    if (kept?.instanceUrl === instanceUrl && age >= 0 && age < KEEP_MS) return kept.me
    try {
      const response = await NekoAuth.authFetch(`${instanceUrl}/api/auth/me`, { cache: 'no-store' })
      if (!response.ok) return null
      const answer = await response.json()
      const me = Object.fromEntries(['username', 'serverLibrary', 'may'].filter((key) => key in answer).map((key) => [key, answer[key]]))
      await chrome.storage.local.set({ [KEPT]: { instanceUrl, at: Date.now(), me } })
      return me
    } catch {
      return null
    }
  }

  // Another account signs in, or the instance refused what was kept.
  function forget() {
    return chrome.storage.local.remove(KEPT)
  }

  function element(tagName, className, text) {
    const node = document.createElement(tagName)
    node.className = className
    if (text) node.textContent = text
    return node
  }

  // Draws into `container`. Returns what the page asks when it saves a post.
  async function mount(container, instanceUrl) {
    let me = await accountOn(instanceUrl)
    let wanted = (await chrome.storage.local.get(WANTED))[WANTED]

    function draw() {
      const place = rules.placeFor(me, wanted)
      container.innerHTML = ''
      if (place.public) container.append(element('p', 'library-notice', rules.EVERYONE_SEES))
      if (!place.offered) return
      const label = element('label', 'library-choice')
      const select = document.createElement('select')
      for (const value of [rules.MINE, rules.SERVER]) {
        const option = element('option', '', rules.LABELS[value])
        option.value = value
        select.append(option)
      }
      select.value = place.library
      const note = element('small', '', place.library === rules.SERVER ? rules.EVERYONE_SEES : '')
      select.addEventListener('change', () => {
        wanted = select.value
        note.textContent = wanted === rules.SERVER ? rules.EVERYONE_SEES : ''
        chrome.storage.local.set({ [WANTED]: wanted })
      })
      label.append(element('span', '', 'Add to'), select, note)
      container.append(label)
    }

    draw()
    return {
      // What to send with a new post; undefined for a server too old to know.
      library: () => rules.placeFor(me, wanted).library,
      may: (what) => me?.may?.[what] !== false,
      // The `detail` of a refusal: true when where posts may go has changed.
      async refused(detail) {
        if (!rules.rightsChanged(detail)) return false
        await forget()
        me = await accountOn(instanceUrl)
        draw()
        return true
      },
    }
  }

  root.NekoBooruLibraryPicker = { mount, forget }
})(globalThis)
