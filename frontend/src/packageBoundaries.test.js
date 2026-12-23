// @vitest-environment node
// Web app packages only import downwards, and only through each other's door
// (index.js). The order is docs/web-package-map.md. A new package needs a line
// in PACKAGES; a file inside a package needs nothing. The big packages are
// split once more, by the same rule, into the folders in INNER.
import { existsSync, readdirSync, readFileSync } from 'node:fs'
import path from 'node:path'
import { fileURLToPath } from 'node:url'
import { expect, it, vi } from 'vitest'

// Reads every file of the app, which a busy disk can stretch past the usual 5 s.
vi.setConfig({ testTimeout: 60_000 })

const SRC = path.dirname(fileURLToPath(import.meta.url))

// Lowest first: a package may import itself and the ones before it.
const PACKAGES = ['api', 'ui', 'account', 'media', 'boorus', 'tags', 'ai', 'posts', 'pools',
  'post', 'upload', 'gallery', 'explore', 'stats', 'settings', 'visitor', 'app']
// Whole screens: none of them may lean on another.
const SCREENS = ['post', 'upload', 'gallery', 'explore', 'stats', 'settings', 'visitor']
// Folders inside a package with a door of their own, lowest first. All of them are
// below the package's loose files, which are the only ones that put them together.
const INNER = {
  boorus: ['sites', 'spelling', 'adapters', 'search', 'importing'],
  post: ['ai-tags', 'optimize'],
  gallery: ['batch', 'booru'],
  settings: ['parts', 'ai'],
}
const ORDER = PACKAGES.flatMap((name) => [...(INNER[name] || []).map((inner) => `${name}/${inner}`), name])

const IMPORT = /(?:\bfrom\s*|\bimport\s*\(?\s*|@import\s+|\bsrc=)['"](\.{1,2}(?:\/[^'"]*)?)['"]/g

const files = readdirSync(SRC, { recursive: true })
  .map((file) => String(file).replaceAll('\\', '/'))
  .filter((file) => /\.(js|vue|css)$/.test(file) && !file.endsWith('.test.js') && file !== 'main.js')
const topOf = (file) => file.split('/')[0]
const packageOf = (file) => ORDER.find((name) => name.includes('/') && `${file}/`.startsWith(`${name}/`)) || topOf(file)

function* crossings() {
  for (const file of files) {
    for (const [, spec] of readFileSync(path.join(SRC, file), 'utf8').matchAll(IMPORT)) {
      const target = path.posix.normalize(path.posix.join(path.posix.dirname(file), spec))
      if (target.startsWith('../') || packageOf(target) === packageOf(file)) continue
      yield { file, target, from: packageOf(file), to: packageOf(target) }
    }
  }
}

it('every file belongs to a package, and every package has a door', () => {
  expect([...new Set(files.map(packageOf))].sort()).toEqual([...ORDER].sort())
  // Nothing imports the screens' own code; the router opens their views.
  const doorless = ORDER.filter((name) => !existsSync(path.join(SRC, name, 'index.js')))
  expect(doorless.filter((name) => !SCREENS.includes(name))).toEqual([])
})

it('packages only import downwards, and no screen imports another', () => {
  const upward = [...crossings()].filter(({ file, from, to }) =>
    file !== 'app/router.js'
    && (ORDER.indexOf(to) > ORDER.indexOf(from)
      || (topOf(from) !== topOf(to) && SCREENS.includes(topOf(from)) && SCREENS.includes(topOf(to)))))
  expect(upward).toEqual([])
})

it('packages are entered through their door', () => {
  const pastTheDoor = [...crossings()].filter(({ file, target, from, to }) =>
    // An inner door is for its own package only.
    target !== (topOf(from) === topOf(to) ? to : topOf(to))
    // <style src> has to name the stylesheet itself.
    && !target.endsWith('.css')
    && !(file === 'app/router.js' && target.endsWith('View.vue')))
  expect(pastTheDoor).toEqual([])
})
