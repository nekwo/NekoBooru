// @vitest-environment node
// Web app packages only import downwards, and only through each other's door
// (index.js). The order is docs/web-package-map.md. A new package needs a line
// in PACKAGES; a file inside a package needs nothing.
import { existsSync, readdirSync, readFileSync } from 'node:fs'
import path from 'node:path'
import { fileURLToPath } from 'node:url'
import { expect, it } from 'vitest'

const SRC = path.dirname(fileURLToPath(import.meta.url))

// Lowest first: a package may import itself and the ones before it.
const PACKAGES = ['api', 'ui', 'account', 'media', 'boorus', 'tags', 'ai', 'posts', 'pools',
  'post', 'upload', 'gallery', 'stats', 'settings', 'app']
// Whole screens: none of them may lean on another.
const SCREENS = ['post', 'upload', 'gallery', 'stats', 'settings']

const IMPORT = /(?:\bfrom\s*|\bimport\s*\(?\s*|@import\s+|\bsrc=)['"](\.{1,2}(?:\/[^'"]*)?)['"]/g

const files = readdirSync(SRC, { recursive: true })
  .map((file) => String(file).replaceAll('\\', '/'))
  .filter((file) => /\.(js|vue|css)$/.test(file) && !file.endsWith('.test.js') && file !== 'main.js')
const packageOf = (file) => file.split('/')[0]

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
  expect([...new Set(files.map(packageOf))].sort()).toEqual([...PACKAGES].sort())
  // Nothing imports the screens' own code; the router opens their views.
  const doorless = PACKAGES.filter((name) => !existsSync(path.join(SRC, name, 'index.js')))
  expect(doorless.filter((name) => !SCREENS.includes(name))).toEqual([])
})

it('packages only import downwards, and no screen imports another', () => {
  const upward = [...crossings()].filter(({ file, from, to }) =>
    file !== 'app/router.js'
    && (PACKAGES.indexOf(to) > PACKAGES.indexOf(from) || (SCREENS.includes(from) && SCREENS.includes(to))))
  expect(upward).toEqual([])
})

it('packages are entered through their door', () => {
  const pastTheDoor = [...crossings()].filter(({ file, target, to }) =>
    target !== to && !(file === 'app/router.js' && target.endsWith('View.vue')))
  expect(pastTheDoor).toEqual([])
})
