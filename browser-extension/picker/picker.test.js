// Run: node browser-extension/picker/picker.test.js
// The insert-media popup, on a server whose posts link to its image CDN.
const assert = require('node:assert')
const fs = require('node:fs')
const path = require('node:path')
const vm = require('node:vm')

const sha256 = 'ab'.repeat(32)
const signed = 'https://cdn.example.com/api/media/cdn/1/x'
const post = {
  id: 7, sha256, extension: '.mp4', tags: [],
  contentUrl: `${signed}/posts/${sha256}.mp4`, thumbUrl: `${signed}/thumbs/${sha256}.0.jpg`,
}

function element() {
  return {
    value: '', children: [], isConnected: true, listeners: {},
    classList: { add() {}, remove() {}, toggle() {} },
    addEventListener(type, listener) { this.listeners[type] = listener },
    appendChild(child) { this.children.push(child) },
  }
}

const asked = []
const written = []
const elements = {}
const answers = {
  '/api/posts?': { results: [post], page: 1, pages: 1 },
  '/api/settings': { posts_dir: '/srv/neko/posts' },
}
const context = vm.createContext({
  URLSearchParams, Blob, setTimeout: () => 0, clearTimeout() {},
  URL: { createObjectURL: () => 'blob:1', revokeObjectURL() {} },
  location: { search: '' },
  window: { addEventListener() {}, close() {} },
  document: {
    getElementById: (id) => (elements[id] ??= element()),
    createElement: element,
    body: { appendChild() {} },
  },
  ClipboardItem: class { constructor(parts) { this.parts = parts } },
  navigator: { clipboard: { write: async ([item]) => { written.push(await item.parts['text/plain'].text()) } } },
  chrome: { runtime: {}, storage: { sync: { get: async () => ({ instanceUrl: 'http://neko.test/' }) } } },
  NekoBooruTagSuggestions: { attach: () => ({ hide() {} }) },
  NekoAuth: {
    authFetch: async (url) => {
      asked.push(url)
      const known = Object.keys(answers).find((part) => url.includes(part))
      return { ok: true, json: async () => answers[known], blob: async () => new Blob(['x']) }
    },
  },
})
const settled = () => new Promise((resolve) => setTimeout(resolve, 20))

;(async () => {
  vm.runInContext(fs.readFileSync(path.join(__dirname, 'picker.js'), 'utf8'), context)
  await settled()
  const [cell] = elements['picker-grid'].children
  vm.runInContext('anchorDownload = async () => {}', context)
  cell.listeners.click()
  await settled()
  assert.deepStrictEqual(asked.filter((url) => url.includes('/media/')), [
    `http://neko.test/api/media/thumbs/ab/${sha256}.jpg`,
    `http://neko.test/api/media/posts/ab/${sha256}.mp4`,
  ])
  assert.deepStrictEqual(written, [`/srv/neko/posts/ab/${sha256}.mp4`])
  console.log('picker: ok')
})().catch((error) => { console.error(error); process.exit(1) })
