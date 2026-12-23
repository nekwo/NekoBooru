// Run: node browser-extension/background/background.test.js
// Who may ask the service worker for something, with all of its scripts loaded.
const assert = require('node:assert')
const fs = require('node:fs')
const path = require('node:path')
const vm = require('node:vm')

const root = path.join(__dirname, '..')
const saved = { instanceUrl: 'https://neko.test/', apiToken: 'secret' }
const asked = []
const opened = []
let onMessage, accessLevel

const anyEvent = { addListener() {} }
const area = { get: async () => ({}), set: async () => {}, remove: async () => {} }
const context = vm.createContext({
  URL, URLSearchParams, Headers, Blob, FileReader: class {
    readAsDataURL() { this.result = 'data:,x'; this.onload?.(); this.onloadend?.() }
  },
  console, setTimeout, clearTimeout, crypto,
  importScripts: (...files) => files.forEach((file) => run(file)),
  fetch: async (url, options) => {
    asked.push([String(url), options?.headers?.get?.('Authorization')])
    return { ok: true, status: 200, headers: new Headers({ 'content-type': 'image/png' }), blob: async () => new Blob(['x']), json: async () => ({ boorus: [] }) }
  },
  chrome: {
    runtime: {
      getURL: (file) => `chrome-extension://ours/${file}`,
      onMessage: { addListener: (listener) => { onMessage = listener } },
      onInstalled: anyEvent, onStartup: anyEvent, openOptionsPage() {},
      sendNativeMessage: (app, message, done) => { asked.push([app]); done({ ok: true }) },
    },
    storage: {
      sync: {
        ...area,
        get: (_names, done) => (done ? done(saved) : Promise.resolve(saved)),
        setAccessLevel: async (level) => { accessLevel = level.accessLevel },
      },
      local: area, session: area, onChanged: anyEvent,
    },
    contextMenus: { create: (_item, done) => done?.(), remove: (_id, done) => done?.(), removeAll: (done) => done(), onClicked: anyEvent },
    action: { onClicked: anyEvent },
    tabs: { sendMessage: (_tab, _message, _where, done) => done({ ok: true }), onRemoved: anyEvent, onUpdated: anyEvent },
    windows: { onRemoved: anyEvent, get: async () => ({ left: 0, top: 0, width: 1000, height: 900 }), create: async ({ url }) => { opened.push(url) } },
    scripting: { executeScript: async () => [] },
    notifications: { create() {}, onClicked: anyEvent },
  },
})
context.self = context.globalThis = context
const run = (file) => vm.runInContext(fs.readFileSync(path.join(root, file), 'utf8'), context, { filename: file })

/** What the sender is answered; null when nobody listens to it. */
const send = (message, url, frameId = 0) => new Promise((resolve) => {
  if (onMessage(message, { url, frameId, tab: { id: 5 } }, resolve) !== true) resolve(null)
})

;(async () => {
  run('background/background.js')
  await new Promise((resolve) => setTimeout(resolve, 20)) // it draws its menu first
  assert.strictEqual(accessLevel, 'TRUSTED_CONTEXTS')
  const paste = (url) => ({ type: 'nekobooru-paste-media-to-tab', tabId: 5, url })
  const file = 'https://neko.test/api/media/posts/ab/x.png'
  const picker = 'chrome-extension://ours/picker/picker.html'

  asked.length = 0
  assert.strictEqual(await send(paste(file), 'https://evil.test/'), null)
  assert.strictEqual(await send({ type: 'nekobooru-start-local-app' }, 'https://evil.test/'), null)
  for (const elsewhere of [
    'https://evil.test/api/media/x', 'https://neko.test.evil.test/api/media/x', 'https://neko.test/api/media/../auth/me',
    'https://neko.test@evil.test/api/media/x', '/api/media/x', 'http://neko.test/api/media/x',
  ]) {
    assert.strictEqual((await send(paste(elsewhere), picker)).ok, false, elsewhere)
  }
  assert.deepStrictEqual(asked, [])

  assert.strictEqual((await send(paste(file), picker)).ok, true)
  assert.deepStrictEqual(asked, [[file, 'Bearer secret']])

  // Only the saved NekoBooru's own page has the window opened that lends it a sign-in.
  const lend = { type: 'nekobooru-open-sign-in', jobId: 'a1-b2' }
  for (const [message, url, frameId] of [
    [lend, 'https://evil.test/upload'], [lend, 'https://neko.test/upload', 3], [lend, 'http://neko.test/upload'],
    [{ ...lend, jobId: '../auth/me' }, 'https://neko.test/upload'], [{ ...lend, jobId: undefined }, 'https://neko.test/upload'],
  ]) {
    assert.strictEqual((await send(message, url, frameId)).ok, false, url)
  }
  assert.match((await send(lend, 'https://evil.test/')).error, /set to https:\/\/neko\.test/)
  assert.deepStrictEqual(opened, [])
  assert.strictEqual((await send(lend, 'https://neko.test/upload')).ok, true)
  saved.instanceUrl = 'http://localhost:8772'
  assert.strictEqual((await send(lend, 'http://127.0.0.1:8772/upload')).ok, true)
  assert.strictEqual((await send(lend, 'http://127.0.0.1:9999/upload')).ok, false)
  assert.deepStrictEqual(opened, Array(2).fill('chrome-extension://ours/upload/sign-in.html?job=a1-b2'))
  console.log('background: ok')
})().catch((error) => { console.error(error); process.exit(1) })
