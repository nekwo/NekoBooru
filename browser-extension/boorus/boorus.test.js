const assert = require('node:assert/strict')
const fs = require('node:fs')
const path = require('node:path')
const vm = require('node:vm')

// Run with: node browser-extension/boorus/boorus.test.js
// The folder's part of the service worker, with a fake browser and a fake instance.

const INSTANCE = 'https://home.test'

function worker({ sync = { instanceUrl: INSTANCE, apiToken: 'mine' }, boorus }) {
  const session = {}
  const menu = new Map()
  const tabs = []
  const asked = []
  const context = vm.createContext({
    URL,
    URLSearchParams,
    console,
    chrome: {
      runtime: {},
      storage: {
        sync: { get: async () => ({ ...sync }) },
        session: {
          get: async (key) => ({ [key]: session[key] }),
          set: async (values) => { Object.assign(session, values) },
          remove: async (key) => { delete session[key] },
        },
      },
      contextMenus: {
        create: (item) => menu.set(item.id, item),
        remove: (id, done) => {
          for (const [key, item] of menu) if (key === id || item.parentId === id) menu.delete(key)
          done()
        },
      },
      tabs: { create: async (options) => { tabs.push(options.url) } },
    },
    NekoAuth: {
      authFetch: async (url) => {
        asked.push(url)
        const { status = 200, body } = await boorus()
        return { ok: status < 300, status, json: async () => body }
      },
    },
  })
  for (const file of ['public-booru.js', 'saved-boorus.js', 'worker.js']) {
    vm.runInContext(fs.readFileSync(path.join(__dirname, file), 'utf8'), context, { filename: file })
  }
  return { door: context.NekoBooruBoorus, sync, session, menu, tabs, asked }
}

const LIST = { boorus: [
  { id: 4, title: 'Cats & %s', address: 'https://cats.test/b/cats', state: 'ok' },
  { id: 5, title: 'Closed', address: 'https://dogs.test/b/dogs', state: 'gone' },
] }
const titles = (menu) => [...menu.values()].map((item) => item.title)

async function run() {
  // The account's boorus are in the menu, and a click searches one of them at home.
  const signedIn = worker({ boorus: () => ({ body: LIST }) })
  await signedIn.door.addMenuItems()
  await signedIn.door.refreshMenu()
  assert.deepEqual(titles(signedIn.menu), ['Search on a booru for “%s”', 'Cats && % s'])
  assert.deepEqual(signedIn.asked, [`${INSTANCE}/api/boorus`])
  await signedIn.door.openFromClick({ menuItemId: 'nekobooru-booru-search-4', selectionText: ' Hatsune Miku ' })
  assert.deepEqual(signedIn.tabs, [`${INSTANCE}/?q=hatsune_miku&sources=nb4`])

  // Security: an account that may not browse boorus is shown none.
  const refused = worker({ boorus: () => ({ status: 403, body: { detail: { code: 'booru_search_disabled' } } }) })
  await refused.door.addMenuItems()
  assert.deepEqual(titles(refused.menu), [])

  // Security: a list that arrives after signing out is neither shown nor kept.
  const leaving = worker({ boorus: async () => { leaving.sync.apiToken = ''; return { body: LIST } } })
  await leaving.door.addMenuItems()
  assert.deepEqual(titles(leaving.menu), [])
  assert.deepEqual(leaving.session, {})

  console.log('boorus tests passed')
}

run().catch((error) => {
  console.error(error)
  process.exitCode = 1
})
