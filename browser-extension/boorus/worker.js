// Service worker: "Search on a booru for ..." with the account's saved boorus, and
// what the buttons on another NekoBooru's public page may do. The last part of the
// folder's door, NekoBooruBoorus.

const BOORU_SEARCH_ID = 'nekobooru-booru-search'
const BOORU_SEARCH_ITEM = /^nekobooru-booru-search-(\d+)$/

// The boorus in the menu now, as text; null when the menu was cleared.
let booruMenuShows = null
let booruMenuWork = Promise.resolve()

// Asks for the list, unless it is kept, and changes the menu when it is another one.
function refreshBooruMenu() {
  booruMenuWork = booruMenuWork.then(drawBooruMenu).catch((error) => {
    console.warn('NekoBooru: could not show the saved boorus', error)
  })
  return booruMenuWork
}

async function drawBooruMenu() {
  const boorus = (await NekoBooruBoorus.saved()).boorus.filter((booru) => booru.state !== 'gone')
  const shows = JSON.stringify(boorus)
  if (shows === booruMenuShows) return
  await new Promise((resolve) => {
    chrome.contextMenus.remove(BOORU_SEARCH_ID, () => {
      void chrome.runtime.lastError // it was not there
      resolve()
    })
  })
  if (boorus.length) {
    chrome.contextMenus.create({
      id: BOORU_SEARCH_ID,
      title: 'Search on a booru for “%s”',
      contexts: ['selection'],
    })
  }
  for (const booru of boorus) {
    chrome.contextMenus.create({
      id: `${BOORU_SEARCH_ID}-${booru.id}`,
      parentId: BOORU_SEARCH_ID,
      title: booruMenuTitle(booru, boorus),
      contexts: ['selection'],
    })
  }
  booruMenuShows = shows
}

// The title is another server's text: in a menu, & and %s would mean something, and two
// boorus may call themselves the same.
function booruMenuTitle({ title, host, state }, boorus) {
  const shared = boorus.filter((other) => other.title === title).length > 1
  const plain = `${title.slice(0, 60)}${shared ? ` (${host})` : ''}`.replace(/%s/g, '% s').replace(/&/g, '&&')
  return state === 'unreachable' ? `${plain} (not reachable)` : plain
}

function addBooruMenuItems() {
  booruMenuShows = null
  return refreshBooruMenu()
}

// The selected text is one tag, searched for on the home page of the instance.
async function searchOnBooru(info, tab) {
  const id = String(info.menuItemId).match(BOORU_SEARCH_ITEM)?.[1]
  const tag = String(info.selectionText || '').trim().toLowerCase().replace(/\s+/g, '_').slice(0, 200)
  if (!id || !tag) return
  const { instanceUrl } = await NekoBooruBoorus.saved()
  if (instanceUrl) openBooruTab(`${instanceUrl}/?${new URLSearchParams({ q: tag, sources: `nb${id}` })}`, tab)
}

function openBooruTab(url, tab) {
  return chrome.tabs.create({ url, ...(tab?.windowId != null ? { windowId: tab.windowId } : {}) })
}

// Which buttons belong on a public page: none on the instance's own.
async function booruPageButtons(tab) {
  const page = NekoBooruBoorus.publicBooruAt(tab?.url)
  const { instanceUrl, mayBrowse } = await NekoBooruBoorus.saved()
  const foreign = Boolean(page && instanceUrl) && page.origin !== new URL(instanceUrl).origin
  return { ok: true, add: foreign && mayBrowse, import: foreign }
}

// Opens the instance's own preview of the booru in the tab, and nothing more: adding it
// takes a click there. The address is the tab's own; the page has no say in it.
async function openAddBooru(tab) {
  const page = NekoBooruBoorus.publicBooruAt(tab?.url)
  if (!page) throw new Error('This is not the page of a public booru.')
  const { instanceUrl } = await NekoBooruBoorus.saved()
  if (!instanceUrl) throw new Error('Set your NekoBooru instance URL in the extension settings first.')
  await openBooruTab(`${instanceUrl}/explore?${new URLSearchParams({ add: page.address })}`, tab)
  // It is asked for again once it may have changed.
  await NekoBooruBoorus.forget()
  return { ok: true }
}

Object.assign(NekoBooruBoorus, {
  addMenuItems: addBooruMenuItems,
  refreshMenu: refreshBooruMenu,
  openFromClick: searchOnBooru,
  pageButtons: booruPageButtons,
  openAdd: openAddBooru,
})
