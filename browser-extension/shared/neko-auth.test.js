// Run: node browser-extension/shared/neko-auth.test.js
// Security: the account's token goes to the saved instance and nowhere else.
const assert = require('node:assert/strict')
const fs = require('node:fs')
const path = require('node:path')
const vm = require('node:vm')

async function sentTo(url, instanceUrl) {
  let sent
  const context = vm.createContext({
    URL, Headers,
    fetch: async (_url, options = {}) => { sent = new Headers(options.headers).get('Authorization') },
    chrome: { storage: { sync: { get: async () => ({ instanceUrl, apiToken: 'secret' }) } } },
  })
  vm.runInContext(fs.readFileSync(path.join(__dirname, 'neko-auth.js'), 'utf8'), context)
  await context.NekoAuth.authFetch(url, { headers: { Accept: 'application/json' } })
  return sent
}

;(async () => {
  for (const [instance, url] of [
    ['https://neko.test', 'https://neko.test/api/posts'],
    ['https://Neko.test:443/', 'https://neko.test/api/posts'],
    ['http://localhost:8772/', 'http://localhost:8772/api/posts?q=a'],
    ['https://home.test/neko/', 'https://home.test/neko/api/posts'],
  ]) assert.equal(await sentTo(url, instance), 'Bearer secret', `${url} on ${instance}`)

  for (const [instance, url] of [
    ['https://neko.test', 'https://other.test/api/posts'],
    ['https://neko.test', 'https://neko.test.other.test/api/posts'],
    ['https://neko.test', 'https://neko.test@other.test/api/posts'],
    ['https://neko.test', 'http://neko.test/api/posts'],
    ['https://neko.test', 'https://neko.test:8443/api/posts'],
    ['https://home.test/neko', 'https://home.test/other/api/posts'],
    ['', 'https://neko.test/api/posts'],
    [undefined, 'https://neko.test/api/posts'],
  ]) assert.equal(await sentTo(url, instance), null, `${url} on ${instance}`)
  console.log('neko-auth: all tests passed')
})().catch((error) => { console.error(error); process.exit(1) })
