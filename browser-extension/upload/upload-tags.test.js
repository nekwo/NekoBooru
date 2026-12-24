// Run: node browser-extension/upload/upload-tags.test.js
// The upload popup's tag box, with its real scripts, a fake page and a fake server.
const assert = require('node:assert/strict')
const fs = require('node:fs')
const path = require('node:path')
const vm = require('node:vm')

const NEEDED = /tag-lookup|tag-suggestions|upload-tags/
const SCRIPTS = [...fs.readFileSync(path.join(__dirname, 'upload.html'), 'utf8').matchAll(/<script src="([^"]+)">/g)]
  .map((match) => match[1]).filter((file) => NEEDED.test(file))

function element() {
  const classes = new Set()
  return {
    value: '', textContent: '', children: [], listeners: {}, style: {},
    classList: { add: (name) => classes.add(name), remove: (name) => classes.delete(name), contains: (name) => classes.has(name) },
    addEventListener(type, listener) { this.listeners[type] = listener },
    append(...added) { this.children.push(...added) },
    appendChild(child) { this.children.push(child) },
    setAttribute() {}, focus() {},
    set innerHTML(html) { this.children = [] },
  }
}

const remote = (name) => ({ name, remote: true, remoteCount: 5, source: 'danbooru', category: 'general' })
const own = { name: 'lands_end', usageCount: 1 }
const settled = () => new Promise((resolve) => setTimeout(resolve, 5))

;(async () => {
  const list = element()
  const els = { tags: element(), tagPills: element() }
  const waiting = []
  const context = vm.createContext({
    els, instanceUrl: 'http://neko.test', knownTagCategories: {}, knownTagDisplayNames: {},
    setTimeout: (done) => { done() }, clearTimeout() {},
    document: { getElementById: () => list, createElement: element },
    NekoAuth: { authFetch: (url) => (url.includes('includeRemote')
      ? new Promise((resolve) => waiting.push((answer) => resolve({ ok: true, json: async () => answer })))
      : Promise.resolve({ ok: true, json: async () => [own] })) },
  })
  for (const file of SCRIPTS) vm.runInContext(fs.readFileSync(path.join(__dirname, file), 'utf8'), context, { filename: file })
  context.setupTagAutocomplete()

  const shown = () => (list.classList.contains('hidden') ? [] : list.children.map((row) => row.children[0].textContent))
  const type = async (word) => {
    els.tags.value = word
    els.tags.listeners.input()
    await settled()
  }
  const boorusAnswer = async (answer) => {
    waiting.pop()(answer)
    await settled()
  }

  await type('land')
  assert.deepEqual(shown(), ['lands_end'])
  await boorusAnswer({ tags: [own, remote('landscape'), remote('landmine')], unanswered: [] })
  assert.deepEqual(shown(), ['lands_end', 'landscape', 'landmine'])

  // Those that fit stay while the next letters are looked up, and when no booru was asked.
  await type('lands')
  assert.deepEqual(shown(), ['lands_end', 'landscape'])
  await boorusAnswer({ tags: [own], unanswered: [] })
  assert.deepEqual(shown(), ['lands_end', 'landscape'])

  // A late answer does not open the list again under a tag that was entered.
  await type('landsc')
  els.tags.listeners.keydown({ key: 'Enter', preventDefault() {} })
  await boorusAnswer({ tags: [remote('landscape')], unanswered: [] })
  assert.deepEqual(shown(), [])
  console.log('upload tags: ok')
})().catch((error) => { console.error(error); process.exit(1) })
