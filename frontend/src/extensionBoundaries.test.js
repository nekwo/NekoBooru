// @vitest-environment node
// The browser extension's folders may only use what sits below them, and only
// through a folder's door: the global object it publishes. Its scripts are plain
// ones that share a scope, so nothing but this test notices a leak, a script
// listed before the one it needs, or a path to a file that has moved. The map
// is docs/extension-package-map.md.
//
// It lives here because the extension has no packages of its own and the web
// app's tests come with a parser.
import fs from 'node:fs'
import path from 'node:path'
import { fileURLToPath } from 'node:url'
import { parseAst } from 'rollup/parseAst'
import { describe, expect, it } from 'vitest'

const ROOT = fileURLToPath(new URL('../../browser-extension/', import.meta.url))

// Lowest first: a folder uses the ones before it, never the ones after it.
// `shared` is a shelf of independent helpers with one object each; every other
// folder has one door, or none when nothing outside uses it.
const FOLDERS = {
  shared: [
    'NekoAuth', 'NekoBooruNotify', 'NekoBooruEntities', 'NekoBooruBooruTags', 'NekoBooruBooruLookup',
    'NekoBooruDanbooruCategories', 'NekoBooruImportRules', 'NekoBooruInstagram', 'NekoBooruMediaUrls',
    'NekoBooruMediaFiles', 'NekoBooruServerLibrary', 'NekoBooruServer', 'NekoBooruLibraryPicker', 'NekoBooruTagLookup', 'NekoBooruTagSuggestions',
  ],
  capture: ['NekoBooruCapture'],
  'reverse-search': ['NekoBooruReverseSearch'],
  boorus: ['NekoBooruBoorus'],
  'site-import': ['NekoBooruSiteImport'],
  upload: ['NekoBooruUpload'],
  picker: ['NekoBooruPicker'],
  options: [],
  background: [],
}
const ORDER = Object.keys(FOLDERS)

// What the browser provides, on top of what Node also has.
const PLATFORM = new Set([
  ...Object.getOwnPropertyNames(globalThis),
  'Audio', 'ClipboardEvent', 'ClipboardItem', 'DataTransfer', 'DragEvent', 'FileReader', 'Image', 'MutationObserver',
  'Node', 'NodeFilter', 'ShadowRoot', 'XMLHttpRequest', 'alert', 'chrome', 'confirm', 'document', 'getComputedStyle',
  'importScripts', 'indexedDB', 'innerHeight', 'innerWidth', 'localStorage', 'location', 'navigator', 'self', 'window',
  'module', 'require', // for the extension's own tests
])
// The global objects the extension publishes are all named this way.
const PUBLISHED = /^Neko[A-Z]\w+$/

const files = fs.readdirSync(ROOT, { recursive: true }).map((file) => file.replaceAll('\\', '/'))
const read = (file) => fs.readFileSync(path.join(ROOT, file), 'utf8')
const folderOf = (file) => file.split('/')[0]
const resolveFrom = (file, target) => path.posix.join(path.posix.dirname(file), target)

function namesIn(pattern) {
  switch (pattern?.type) {
    case 'Identifier': return [pattern.name]
    case 'ObjectPattern': return pattern.properties.flatMap((entry) => namesIn(entry.argument || entry.value))
    case 'ArrayPattern': return pattern.elements.flatMap(namesIn)
    case 'AssignmentPattern': return namesIn(pattern.left)
    case 'RestElement': return namesIn(pattern.argument)
    default: return []
  }
}

const isFunction = (node) => /Function/.test(node.type)
const children = (node) => Object.values(node).flat().filter((value) => value && typeof value.type === 'string')

function declaredIn(statements) {
  return statements.flatMap((node) => {
    if (node.type === 'VariableDeclaration') return node.declarations.flatMap((entry) => namesIn(entry.id))
    return /^(Function|Class)Declaration$/.test(node.type) ? [node.id.name] : []
  })
}

// What one script puts in the shared scope, what it takes from it (and whether
// while loading or only later, inside a function), and the strings that name files.
function analyse(file) {
  const program = parseAst(read(file))
  const facts = { declares: declaredIn(program.body), publishes: [], uses: new Map(), paths: [], imports: [], injects: [] }
  const scopes = []
  const use = (name, later) => {
    if (scopes.some((scope) => scope.has(name))) return
    facts.uses.set(name, (facts.uses.get(name) ?? true) && later)
  }
  const inScope = (names, visit) => {
    scopes.push(new Set(names))
    visit()
    scopes.pop()
  }
  const strings = (nodes) => nodes.filter((node) => node.type === 'Literal').map((node) => node.value)

  function visitFunction(node, later) {
    const names = ['arguments', node.id?.name, ...node.params.flatMap(namesIn)]
    inScope(names, () => {
      node.params.forEach((param) => visitPattern(param, later))
      visit(node.body, later)
    })
  }

  // Declared names are not uses; default values and computed keys are.
  function visitPattern(node, later) {
    if (node?.type === 'AssignmentPattern') visit(node.right, later)
    if (node?.type === 'AssignmentPattern') visitPattern(node.left, later)
    if (node?.type === 'ArrayPattern') node.elements.forEach((entry) => visitPattern(entry, later))
    if (node?.type === 'RestElement') visitPattern(node.argument, later)
    if (node?.type === 'ObjectPattern') {
      node.properties.forEach((entry) => {
        if (entry.computed) visit(entry.key, later)
        visitPattern(entry.value || entry.argument, later)
      })
    }
  }

  function visit(node, later) {
    if (!node) return
    if (isFunction(node)) return void visitFunction(node, true)
    switch (node.type) {
      case 'Identifier': return void use(node.name, later)
      case 'Literal':
        if (/^[\w./-]+\.(html|js|css)$|^[\w.-]*\/[\w./-]+\.png$/.test(node.value)) facts.paths.push(node.value)
        return
      case 'MemberExpression':
        if (!node.computed && PUBLISHED.test(node.property.name)) use(node.property.name, later)
        visit(node.object, later)
        if (node.computed) visit(node.property, later)
        return
      case 'AssignmentExpression':
        if (node.left.type === 'MemberExpression' && PUBLISHED.test(node.left.property.name)) {
          facts.publishes.push(node.left.property.name)
        } else {
          visit(node.left, later)
        }
        return void visit(node.right, later)
      case 'CallExpression':
        if (node.callee.name === 'importScripts') facts.imports.push(...strings(node.arguments))
        // A function called where it is written runs right away.
        if (isFunction(node.callee)) visitFunction(node.callee, later)
        else visit(node.callee, later)
        return node.arguments.forEach((argument) => visit(argument, later))
      case 'Property':
        if (node.key.name === 'files' && node.value.type === 'ArrayExpression') facts.injects.push(strings(node.value.elements))
      // falls through
      case 'PropertyDefinition':
      case 'MethodDefinition':
        if (node.computed) visit(node.key, later)
        return void visit(node.value, later)
      case 'VariableDeclarator':
        visitPattern(node.id, later)
        return void visit(node.init, later)
      case 'LabeledStatement': return void visit(node.body, later)
      case 'BreakStatement':
      case 'ContinueStatement': return
      case 'CatchClause': return inScope(namesIn(node.param), () => visit(node.body, later))
      case 'SwitchStatement':
        return inScope(declaredIn(node.cases.flatMap((entry) => entry.consequent)), () => children(node).forEach((child) => visit(child, later)))
      case 'BlockStatement':
        return inScope(declaredIn(node.body), () => node.body.forEach((child) => visit(child, later)))
      case 'ForStatement':
      case 'ForInStatement':
      case 'ForOfStatement':
        return inScope(declaredIn([node.init || node.left].filter(Boolean)), () => children(node).forEach((child) => visit(child, later)))
      default: return children(node).forEach((child) => visit(child, later))
    }
  }

  inScope(facts.declares, () => program.body.forEach((node) => visit(node, false)))
  return facts
}

const scripts = files.filter((file) => file.endsWith('.js') && !file.endsWith('.test.js'))
const facts = Object.fromEntries(scripts.map((file) => [file, analyse(file)]))
const manifest = JSON.parse(read('manifest.json'))
const pages = files.filter((file) => file.endsWith('.html'))
const linksOf = (page) => [...read(page).matchAll(/\b(?:src|href)="([^"#:]+)"/g)].map((match) => resolveFrom(page, match[1]))
// A path in a script is relative when it says so (require), else from the
// extension's root, which is how the browser reads the ones we hand it.
const pathFrom = (file, target) => (target.startsWith('.') ? resolveFrom(file, target) : target.replace(/^\//, ''))

// Every list of scripts that end up in one scope, in the order they load.
const worker = manifest.background.service_worker
const contexts = [
  [worker, [...(facts[worker]?.imports || []).map((file) => pathFrom(worker, file)), worker]],
  ...pages.map((page) => [page, linksOf(page).filter((file) => file.endsWith('.js'))]),
  ...manifest.content_scripts.map((entry, index) => [`content_scripts[${index}]`, entry.js]),
  ...scripts.flatMap((file) => facts[file].injects.map((list) => [`the list injected by ${file}`, list])),
]

function problemsWith(check) {
  return [...new Set(contexts.flatMap(([context, list]) => {
    const loaded = list.filter((file) => facts[file])
    return loaded.flatMap((file, index) => [...facts[file].uses].flatMap(([name, later]) => {
      const defines = (other) => facts[other].declares.includes(name) || facts[other].publishes.includes(name)
      // Its own name, wherever else that is defined too.
      if (defines(file)) return []
      const owner = loaded.find(defines)
      const problem = check({ name, later, file, index, owner, ownerIndex: loaded.indexOf(owner), elsewhere: scripts.find(defines) })
      return problem ? [`${context}: ${file} ${problem}`] : []
    }))
  }))]
}

describe('browser extension folders', () => {
  it('keeps every script in a folder of the map, and loads it somewhere', () => {
    const loaded = new Set(contexts.flatMap(([, list]) => list))
    expect(scripts.filter((file) => !(folderOf(file) in FOLDERS) || !loaded.has(file))).toEqual([])
  })

  it('uses other folders only downwards and through their door', () => {
    expect(problemsWith(({ name, file, owner, elsewhere }) => {
      // Without an owner in this list it is still a reach, unless the browser has that name.
      const target = owner || (PLATFORM.has(name) ? null : elsewhere)
      if (!target || folderOf(target) === folderOf(file)) return ''
      if (ORDER.indexOf(folderOf(target)) > ORDER.indexOf(folderOf(file))) return `reaches up to ${name} in ${target}`
      return FOLDERS[folderOf(target)].includes(name) ? '' : `uses ${name}, which is private to ${target}`
    })).toEqual([])
  })

  it('loads a script after what it needs', () => {
    expect(problemsWith(({ name, later, file, index, owner, ownerIndex }) => {
      if (!owner) return PLATFORM.has(name) ? '' : `uses ${name}, which nothing in this list defines`
      // Scripts of one folder may name each other freely inside functions.
      const late = ownerIndex > index && !(later && folderOf(owner) === folderOf(file))
      return late ? `loads before ${owner}, which defines ${name}` : ''
    })).toEqual([])
  })

  // Content scripts of every entry that matches a page share one scope there,
  // apart from the entry that runs in the page's own world.
  it('declares no name twice in one scope', () => {
    const isolated = manifest.content_scripts.filter((entry) => entry.world !== 'MAIN').flatMap((entry) => entry.js)
    const twice = [...contexts, ['content scripts', isolated]].flatMap(([context, list]) => {
      const owner = new Map()
      return [...new Set(list)].flatMap((file) => (facts[file]?.declares || []).flatMap((name) => {
        if (owner.has(name)) return [`${context}: ${name} in ${owner.get(name)} and ${file}`]
        owner.set(name, file)
        return []
      }))
    })
    expect(twice).toEqual([])
  })

  it('names only files that exist', () => {
    const named = [
      ...[worker, manifest.options_ui.page, ...Object.values(manifest.icons), ...manifest.content_scripts.flatMap((entry) => entry.js)]
        .map((file) => ['manifest.json', file]),
      ...pages.flatMap((page) => linksOf(page).map((file) => [page, file])),
      ...scripts.flatMap((file) => facts[file].paths.map((target) => [file, pathFrom(file, target)])),
    ]
    expect(named.filter(([, file]) => !files.includes(file)).map(([from, file]) => `${from}: ${file}`)).toEqual([])
  })
})
