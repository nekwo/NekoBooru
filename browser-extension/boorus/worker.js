// Service worker: "Search on a booru for ..." with the account's saved boorus. The last
// part of the folder's door, NekoBooruBoorus.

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

Object.assign(NekoBooruBoorus, {
  addMenuItems: addBooruMenuItems,
  refreshMenu: refreshBooruMenu,
  openFromClick: searchOnBooru,
})
