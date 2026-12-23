// Run: node browser-extension/upload/sign-in.test.js
// The window that lends an upload the reader's sign-in, with its real scripts and a fake browser.
const assert = require('node:assert/strict')
const fs = require('node:fs')
const path = require('node:path')
const vm = require('node:vm')

const SCRIPTS = [...fs.readFileSync(path.join(__dirname, 'sign-in.html'), 'utf8').matchAll(/<script src="([^"]+)">/g)].map((match) => match[1])
const VIDEO = 'https://youtu.be/abc'
const cookie = (name, domain) => ({ name, value: `value of ${name}`, domain, path: '/', secure: true, httpOnly: true, session: true })
const JAR = [cookie('LOGIN_INFO', '.youtube.com'), cookie('PREF', '.youtube.com'), cookie('bank', '.bank.test')]

async function openWindow({ instanceUrl = 'https://home.test/', sourceUrl = VIDEO, jar = JAR } = {}) {
  const elements = {}
  const asked = []
  const read = []
  let closed = false
  const element = () => {
    const classes = new Set(['hidden'])
    return {
      textContent: '', listeners: {},
      classList: { add: (name) => classes.add(name), remove: (name) => classes.delete(name), contains: (name) => classes.has(name) },
      addEventListener(type, listener) { this.listeners[type] = listener },
    }
  }
  const context = vm.createContext({
    URL, URLSearchParams, Headers, TypeError,
    setTimeout: (done) => done(),
    location: { search: '?job=job-1' },
    document: { getElementById: (id) => (elements[id] ??= element()) },
    chrome: {
      storage: { sync: { get: async () => ({ instanceUrl, apiToken: 'secret' }) } },
      cookies: { getAll: ({ domain }, done) => {
        read.push(domain)
        done(jar.filter((each) => each.domain === domain || each.domain === `.${domain}`))
      } },
    },
    fetch: async (url, options = {}) => {
      asked.push({ url, token: new Headers(options.headers).get('Authorization'), body: options.body, redirect: options.redirect })
      return { ok: true, status: 200, headers: new Headers(), json: async () => ({ id: 'job-1', sourceUrl }) }
    },
  })
  context.window = { close: () => { closed = true } }
  for (const file of SCRIPTS) vm.runInContext(fs.readFileSync(path.join(__dirname, file), 'utf8'), context, { filename: file })
  const settled = () => new Promise((resolve) => setTimeout(resolve, 20))
  await settled()
  return {
    elements, asked, read, closed: () => closed,
    asks: () => !elements.question?.classList.contains('hidden') && Boolean(elements.question),
    async allow() { await elements.allow.listeners.click(); await settled() },
  }
}

async function run() {
  const page = await openWindow()
  assert.equal(page.asks(), true)
  assert.equal(page.elements.server.textContent, 'home.test')
  assert.equal(page.elements.video.textContent, VIDEO)
  // Nothing is read or sent before the reader allows it.
  assert.deepEqual(page.read, [])
  assert.deepEqual(page.asked.map(({ url }) => url), ['https://home.test/api/upload-jobs/job-1'])

  await page.allow()
  assert.deepEqual(page.read, ['youtube.com'])
  const sent = page.asked[1]
  assert.deepEqual([page.asked.length, sent.url, sent.token, sent.redirect], [2, 'https://home.test/api/upload-jobs/job-1/sign-in', 'Bearer secret', 'error'])
  const { cookies } = JSON.parse(sent.body)
  assert.match(cookies, /^# Netscape HTTP Cookie File\n/)
  assert.ok(cookies.includes('#HttpOnly_.youtube.com\tTRUE\t/\tTRUE\t0\tLOGIN_INFO\tvalue of LOGIN_INFO\n'))
  assert.ok(!cookies.includes('bank'))
  assert.equal(page.closed(), true)

  // Not asked at all: for another site, or when the login would cross the internet in the open.
  for (const wrong of [
    { sourceUrl: 'https://bank.test/video' }, { sourceUrl: 'https://youtube.com.bank.test/' }, { instanceUrl: 'http://10.home.test' },
  ]) {
    const refused = await openWindow(wrong)
    assert.equal(refused.asks(), false, JSON.stringify(wrong))
    assert.deepEqual(refused.read, [])
  }
  assert.equal((await openWindow({ instanceUrl: 'http://192.168.1.5:8772' })).asks(), true)

  const signedOut = await openWindow({ jar: [cookie('PREF', '.youtube.com')] })
  await signedOut.allow()
  assert.equal(signedOut.asked.length, 1)
  assert.match(signedOut.elements.status.textContent, /not signed in to YouTube/)
  assert.equal(signedOut.elements['site-link'].href, 'https://www.youtube.com/')
  console.log('sign-in: all tests passed')
}

run().catch((error) => { console.error(error); process.exitCode = 1 })
