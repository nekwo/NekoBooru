const assert = require('node:assert/strict')
const fs = require('node:fs')
const path = require('node:path')
const vm = require('node:vm')

// Run with: node browser-extension/site-import/nekobooru-buttons.test.js
// The buttons on another NekoBooru's public page, on a fake page.

class FakeNode {
  constructor() {
    this.children = []
    this.style = {}
    this.hidden = false
  }

  append(...nodes) { this.children.push(...nodes) }
  attachShadow({ mode }) { this.mode = mode; return this.shadow = new FakeNode() }
  addEventListener(_type, run) { this.click = run }
}

async function open(address, booruInHead, offered = { ok: true, add: true, import: true }) {
  const sent = []
  const ticks = []
  const root = new FakeNode()
  const location = { href: address }
  const context = {
    URL,
    location,
    document: {
      documentElement: root,
      querySelector: () => (booruInHead ? { getAttribute: () => booruInHead } : null),
      createElement: () => new FakeNode(),
    },
    setInterval: (run) => ticks.push(run),
    setTimeout: () => {},
    chrome: { runtime: { sendMessage: async (message) => { sent.push(message); return sent.length === 1 ? offered : { ok: true } } } },
  }
  context.window = context
  context.top = context
  vm.createContext(context)
  for (const file of ['../boorus/public-booru.js', 'nekobooru-buttons.js']) {
    vm.runInContext(fs.readFileSync(path.join(__dirname, file), 'utf8'), context, { filename: file })
  }
  await new Promise(setImmediate)
  const [host] = root.children
  return {
    host,
    buttons: host?.shadow.children[0].children || [],
    sent,
    goTo: (href) => { location.href = href; ticks.forEach((run) => run()) },
  }
}

const visible = (page) => page.buttons.filter((node) => !node.hidden).map((node) => node.textContent)
const plain = (value) => JSON.parse(JSON.stringify(value))

async function run() {
  const page = await open('https://cats.test/b/cats', 'cats')
  assert.deepEqual(visible(page), ['Add this booru'])
  page.goTo('https://cats.test/b/cats?post=31')
  assert.deepEqual(visible(page), ['Add this booru', 'Import this post'])

  // Security: the page can press nothing itself, and cannot reach the buttons.
  assert.equal(page.host.mode, 'closed')
  for (const button of page.buttons) await button.click({ isTrusted: false })
  assert.equal(page.sent.length, 1)

  for (const button of page.buttons) await button.click({ isTrusted: true })
  assert.deepEqual(plain(page.sent.slice(1)), [
    { type: 'nekobooru-add-booru' },
    { type: 'nekobooru-open-site-import', job: { kind: 'nekobooru', postId: '31' } },
  ])

  // Away from the booru, with its tag still in the head.
  page.goTo('https://cats.test/b/other')
  assert.match(page.host.style.cssText, /display: none/)

  // Not the page the tag speaks of, no tag, or nothing to offer: no buttons.
  assert.equal((await open('https://cats.test/b/cats', 'dogs')).host, undefined)
  assert.equal((await open('https://board.test/b/cats', '')).host, undefined)
  assert.equal((await open('https://cats.test/b/cats', 'cats', { ok: true, add: false, import: false })).host, undefined)
  console.log('nekobooru-buttons tests passed')
}

run().catch((error) => {
  console.error(error)
  process.exitCode = 1
})
