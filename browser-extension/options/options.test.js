// Run: node browser-extension/options/options.test.js
// The settings page, with its real scripts, a fake browser and two servers.
const assert = require('node:assert/strict')
const fs = require('node:fs')
const path = require('node:path')
const vm = require('node:vm')

const SCRIPTS = [...fs.readFileSync(path.join(__dirname, 'options.html'), 'utf8').matchAll(/<script src="([^"]+)">/g)].map((match) => match[1])

function openPage(sync) {
  const elements = {}
  const asked = []
  const element = () => {
    const classes = new Set()
    return {
      value: '', textContent: '', listeners: {},
      classList: { toggle: (name, on) => (on ? classes.add(name) : classes.delete(name)), remove: (name) => classes.delete(name), contains: (name) => classes.has(name) },
      addEventListener(type, listener) { this.listeners[type] = listener },
    }
  }
  const context = vm.createContext({
    URL, Headers,
    document: { getElementById: (id) => (elements[id] ??= element()) },
    chrome: { storage: {
      sync: { get: async () => ({ ...sync }), set: async (values) => { Object.assign(sync, values) },
        remove: async (keys) => { for (const key of keys) delete sync[key] } },
      local: { remove: async () => {} },
    } },
    fetch: async (url, options = {}) => {
      asked.push({ url, token: new Headers(options.headers).get('Authorization'), method: options.method })
      if (options.method === 'DELETE') throw new TypeError('Failed to fetch') // the server is gone
      return { ok: true, status: 200, json: async () => ({ isAdmin: true, booruSuggestEnabled: true }) }
    },
  })
  for (const file of SCRIPTS) vm.runInContext(fs.readFileSync(path.join(__dirname, file), 'utf8'), context, { filename: file })
  const settled = () => new Promise((resolve) => setTimeout(resolve, 20))
  return {
    elements, asked, settled,
    async type(id, value) { elements[id].value = value; elements[id].listeners.change?.(); await settled() },
    async click(id) { await elements[id].listeners.click(); await settled() },
  }
}

const signedIn = () => ({ instanceUrl: 'https://home.test', apiToken: 'secret', accountUsername: 'neko' })
const ended = (page) => page.asked.filter(({ method }) => method === 'DELETE').map(({ url, token }) => [url, token])
const toOther = (page) => page.asked.filter(({ url }) => !url.startsWith('https://home.test/'))

async function run() {
  // Security: an address that is only typed gets no token, and neither does it once saved.
  const sync = signedIn()
  const page = openPage(sync)
  await page.settled()
  assert.equal(page.asked[0].token, 'Bearer secret')
  await page.type('instance', 'https://other.test')
  assert.equal(page.elements['booru-suggest'].disabled, true)
  await page.click('test')
  await page.click('save')
  assert.deepEqual(toOther(page).filter(({ token }) => token), [])
  assert.equal(sync.instanceUrl, 'https://other.test')
  assert.equal(sync.apiToken, '')
  assert.equal(page.elements['api-token'].value, '')
  assert.match(page.elements.status.textContent, /another server, so you are logged out/)
  assert.equal(page.elements['logged-out-view'].classList.contains('hidden'), false)
  // The token that was dropped ends where it was made.
  assert.deepEqual(ended(page), [['https://home.test/api/auth/token', 'Bearer secret']])

  // A token made on the new server is kept, and the same server written another way changes nothing.
  await page.type('instance', 'https://home.test')
  page.elements['api-token'].value = 'new one'
  await page.click('save')
  assert.equal(sync.apiToken, 'new one')
  await page.type('instance', 'https://HOME.test:443/')
  await page.click('save')
  assert.equal(sync.apiToken, 'new one')
  assert.match(page.elements.status.textContent, /^Saved!/)

  // Logging out ends the token of a login, whatever address is typed, but not one that was pasted.
  await page.click('logout')
  assert.equal(ended(page).length, 1)
  const login = signedIn()
  const other = openPage(login)
  await other.settled()
  await other.type('instance', 'https://other.test')
  await other.click('logout')
  assert.deepEqual(login, { instanceUrl: 'https://home.test' })
  assert.equal(other.elements.status.textContent, 'Logged out.')
  assert.deepEqual(ended(other), [['https://home.test/api/auth/token', 'Bearer secret']])
  console.log('options: all tests passed')
}

run().catch((error) => { console.error(error); process.exit(1) })
