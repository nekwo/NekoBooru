const assert = require('node:assert/strict')
const fs = require('node:fs')
const path = require('node:path')
const vm = require('node:vm')
const fixture = require('../shared/booru-import-rules.fixture.json')

// Run with: node browser-extension/site-import/site-import.test.js
// Drives the import page (site-import.html and its scripts, loaded in the
// order the page loads them) against a fake NekoBooru, for the shared cases
// in booru-import-rules.fixture.json. The web app's import queue runs the
// same file in frontend/src/boorus/importing/useImportQueue.fixture.test.js.

const INSTANCE = 'http://neko.test'
const PAGE_SCRIPTS = [...fs.readFileSync(path.join(__dirname, 'site-import.html'), 'utf8')
  .matchAll(/<script src="([^"]+)"><\/script>/g)]
  .map((match) => match[1])
  .filter((file) => !file.endsWith('neko-auth.js'))

class FakeElement {
  constructor(tagName, onFinal = null) {
    this.tagName = tagName
    this.children = []
    this.style = {}
    this.dataset = {}
    this.classList = { add() {}, remove() {} }
    this.texts = []
    this.text = ''
    this.kind = ''
    this.onFinal = onFinal
  }

  get textContent() { return this.text }
  set textContent(value) {
    this.text = String(value)
    this.texts.push(this.text)
  }

  get className() { return this.kind }
  set className(value) {
    this.kind = value
    if (this.onFinal && (value === 'error' || value === 'success')) this.onFinal()
  }

  set innerHTML(_value) { this.children = [] }
  appendChild(child) { this.children.push(child); return child }
  append(...children) { this.children.push(...children) }
  querySelector(selector) { return this.children.find((child) => child.tagName === selector) || null }
  // The page asks only for the tick boxes of the rows.
  querySelectorAll() { return this.children.flatMap((child) => (child.tagName === 'input' ? [child] : child.querySelectorAll())) }
  // A button that is waited for is clicked at once.
  addEventListener(type, run) { if (type === 'click') setImmediate(run) }
}

const ok = (body) => ({ status: 200, body })

function fakeBackend(routes) {
  return (method, url, body) => {
    const { pathname, searchParams } = new URL(url)
    if (pathname === '/api/health') return ok({ status: 'ok' })
    if (pathname === '/api/info') return ok({ version: routes.version || '4.9.0' })
    if (pathname.startsWith('/api/uploads/from-url/progress/')) return ok({ received: 0, total: 0 })
    if (pathname === '/api/auth/me' && routes.me) return ok(routes.me)
    if (pathname === '/api/uploads/from-url' || pathname === '/api/uploads/from-pixiv-ugoira') return routes.fromUrl(body)
    if (pathname.startsWith('/api/uploads/imports/')) return routes.outcome()
    if (pathname === '/api/boorus') return ok({ boorus: routes.boorus || [] })
    if (pathname === '/api/boorus/4/posts/31') return ok(routes.post)
    if (pathname === '/api/uploads/from-booru') return ok({ token: 'relayed' })
    if (pathname === '/api/posts/tagging') return method === 'POST' ? routes.tagLater(body) : routes.tagging(searchParams.get('ids'))
    if (method === 'POST' && pathname.endsWith('/auto-tags/apply')) return ok({})
    if (method === 'POST' && pathname === '/api/uploads') return routes.upload()
    if (pathname.startsWith('/api/uploads/pieces') && routes.pieces) return routes.pieces(method, pathname, searchParams, body)
    if (method === 'GET' && pathname === '/api/posts') return routes.search?.(searchParams.get('q')) || ok({ results: [] })
    if (method === 'POST' && pathname === '/api/posts') return routes.createPost(body)
    if (pathname.startsWith('/api/upload-jobs/')) return routes.job()
    if (method === 'GET' && /^\/api\/posts\/\d+$/.test(pathname)) return ok({ id: 50, tags: ['of_library'], safety: 'safe' })
    const restore = pathname.match(/^\/api\/posts\/(\d+)\/restore$/)
    if (method === 'POST' && restore) return routes.restore(Number(restore[1]))
    if (method === 'PUT' && /^\/api\/posts\/\d+$/.test(pathname)) return ok({})
    return { status: 404, body: { detail: `No fake route for ${method} ${pathname}` } }
  }
}

// Runs one import job through the page. Resolves with every request the page
// made, the waits it scheduled (download progress polls aside) and its rows.
// `stored` is the extension's local storage, to look at or to use again.
async function runImport(job, routes, { fetch, tabs, scripting, stored = {} } = {}) {
  const requests = []
  const sleeps = []
  let finish
  const finished = new Promise((resolve) => { finish = resolve })
  const elements = {}
  const backend = fakeBackend(routes)
  const context = {
    console,
    URL,
    URLSearchParams,
    crypto: globalThis.crypto,
    location: { search: '?job=job-1' },
    document: {
      getElementById: (id) => (elements[id] ||= new FakeElement('div', id === 'status' ? () => finish() : null)),
      createElement: (tagName) => new FakeElement(tagName),
    },
    setTimeout: (callback, ms) => {
      // The progress poll (1 s) never fires; every other wait is recorded and
      // skipped.
      if (ms === 1000) return 0
      sleeps.push(ms)
      setImmediate(callback)
      return 0
    },
    clearTimeout: () => {},
    ...(fetch ? { fetch, FormData, Blob } : {}),
    chrome: {
      storage: {
        sync: { get: async () => ({ instanceUrl: INSTANCE }) },
        session: { get: async () => ({}), set: async () => {} },
        local: {
          get: async (key) => ({ [key]: key === 'job-1' ? job : stored[key] }),
          set: async (values) => { Object.assign(stored, values) },
          remove: async (key) => { delete stored[key] },
        },
      },
      runtime: { sendMessage: async () => {}, openOptionsPage() {} },
      notifications: { create() {} },
      ...(tabs ? { tabs, scripting } : {}),
    },
    addEventListener() {},
    removeEventListener() {},
    NekoAuth: {
      headersFor: async () => ({}),
      authFetch: async (url, options = {}) => {
        const method = options.method || 'GET'
        const body = typeof options.body === 'string' ? JSON.parse(options.body) : options.body instanceof Blob ? options.body : null
        requests.push({ method, path: new URL(url).pathname, body })
        const answer = backend(method, url, body)
        return { ok: answer.status < 300, status: answer.status, headers: new Headers(answer.headers), json: async () => answer.body }
      },
    },
  }
  context.globalThis = context
  vm.createContext(context)
  for (const file of PAGE_SCRIPTS) {
    vm.runInContext(fs.readFileSync(path.join(__dirname, file), 'utf8'), context, { filename: file })
  }
  await Promise.race([
    finished,
    new Promise((_, reject) => setTimeout(() => reject(new Error(`import did not finish: ${elements.status?.text}`)), 2000)),
  ])
  const rows = (elements.items?.children || []).map((row) => ({
    state: row.className,
    texts: row.querySelector('strong').texts,
  }))
  const place = elements['library-place']?.children || []
  return { requests, sleeps, rows, place, status: elements.status?.text }
}

function mediaFor(postId, extra = {}) {
  return {
    type: 'image',
    url: `https://cdn.donmai.test/original/${postId}.png`,
    referer: 'https://danbooru.donmai.us/',
    postId,
    label: `Danbooru #${postId}`,
    safety: 'safe',
    tags: [`danbooru_${postId}`],
    tagCategories: { [`danbooru_${postId}`]: 'meta' },
    tagDisplayNames: {},
    source: `https://danbooru.donmai.us/posts/${postId}`,
    ...extra,
  }
}

function singleJob(postId, item) {
  return {
    kind: 'danbooru',
    postId,
    title: `Danbooru #${postId}`,
    canonicalUrl: `https://danbooru.donmai.us/posts/${postId}`,
    groupTag: `danbooru_${postId}`,
    media: [{ ...mediaFor(postId, item), index: 0 }],
  }
}

function searchJob(media) {
  return {
    kind: 'danbooru_search',
    postId: '1girl|1',
    title: 'Danbooru: 1girl',
    canonicalUrl: 'https://danbooru.donmai.us/posts?tags=1girl&page=1',
    groupTag: '1girl',
    unavailable: [],
    media: media.map((item, index) => ({ ...item, index })),
  }
}

const tests = []
const test = (name, run) => tests.push({ name, run })

test('Retry-After hints', () => {
  const rules = require('../shared/booru-import-rules.js')
  for (const entry of fixture.throttleHints) {
    assert.equal(rules.throttleDelayMs(entry.error, entry.attempt), entry.expectedMs, entry.name)
  }
})

test('download progress text', () => {
  const { downloadProgressText } = require('./site-import-core.js')
  for (const entry of fixture.progressText) {
    assert.equal(downloadProgressText(entry.progress, entry.elapsedMs), entry.expected)
  }
})

test('tag display names', () => {
  const { booruDisplayNames } = require('./site-import-shared.js')
  for (const entry of fixture.displayNames) {
    const names = booruDisplayNames([entry.tag])
    assert.deepEqual(names, entry.display === null ? {} : { [entry.tag]: entry.display }, entry.tag)
  }
})

for (const entry of fixture.postBody) {
  test(`post body: ${entry.name}`, async () => {
    const { requests } = await runImport(singleJob(entry.postId, entry.import), {
      fromUrl: () => ok({ token: entry.contentToken }),
      createPost: () => ok({ id: 100 }),
    })
    const create = requests.find((request) => request.method === 'POST' && request.path === '/api/posts')
    assert.deepEqual(create.body, { ...entry.expected, autoTag: false, autoTagProfile: 'gelbooru_import', mayAnswerLater: true })
  })
}

// A server before 4.9.0 takes only the whole list of a post's tags.
for (const entry of fixture.merge) for (const version of ['4.10.0', '4.7.0']) {
  test(`merge on ${version}: ${entry.name}`, async () => {
    const restores = []
    const { requests, rows } = await runImport(singleJob(entry.postId, entry.import), {
      fromUrl: () => ok({ token: 'tok' }),
      createPost: () => ({ status: 409, body: { detail: { code: 'duplicate_post', ...entry.duplicate } } }),
      restore: (id) => { restores.push(id); return ok(entry.restored) },
      version,
    })
    assert.deepEqual(restores, entry.restored ? [entry.duplicate.postId] : [])
    const put = requests.find((request) => request.method === 'PUT')
    assert.equal(put.path, `/api/posts/${entry.duplicate.postId}`)
    const { addTags, ...rest } = entry.expected
    assert.deepEqual(put.body, version === '4.7.0' ? { tags: entry.wholeList, ...rest } : entry.expected)
    assert.equal(rows[0].state, 'done')
  })
}

for (const entry of fixture.pacingRuns) {
  test(`pacing: ${entry.name}`, async () => {
    const inLibrary = new Set(entry.posts.filter((post) => post.inLibrary).map((post) => `danbooru_${post.postId}`))
    const { requests, sleeps, rows } = await runImport(searchJob(entry.posts.map((post) => mediaFor(post.postId))), {
      search: (q) => (inLibrary.has(q) ? ok({ results: [{ id: 50, tags: [q], safety: 'safe', source: '' }] }) : null),
      fromUrl: () => ok({ token: 'tok' }),
      createPost: () => ok({ id: 100 }),
    })
    assert.deepEqual(sleeps, entry.expectedSleepsMs)
    assert.equal(requests.filter((request) => request.path === '/api/uploads/from-url').length, entry.posts.length - inLibrary.size)
    assert.deepEqual(rows.map((row) => row.state), entry.posts.map(() => 'done'))
  })
}

for (const entry of fixture.throttle) {
  test(`throttle: ${entry.name}`, async () => {
    let calls = 0
    const { sleeps, rows } = await runImport(searchJob([mediaFor('21')]), {
      fromUrl: () => {
        const failure = entry.failures[calls++]
        return failure ? { status: 502, body: { detail: failure } } : ok({ token: 'tok' })
      },
      createPost: () => ok({ id: 100 }),
    })
    assert.deepEqual(sleeps, entry.expectedSleepsMs)
    assert.deepEqual(rows[0].texts.filter((text) => text.includes('slow down')), entry.expectedRetryTexts)
    assert.equal(rows[0].state, entry.outcome === 'imported' ? 'done' : 'failed')
    if (entry.finalMessage) assert.equal(rows[0].texts.at(-1), entry.finalMessage)
  })
}

test('a Danbooru original is downloaded by the extension and uploaded, not fetched by the backend', async () => {
  const fetched = []
  const fetch = async (url, options) => {
    fetched.push({ url, options })
    return new Response(new Uint8Array([1, 2, 3]), { headers: { 'content-type': 'image/png', 'content-length': '3' } })
  }
  const job = singleJob('7', { url: 'https://cdn.donmai.us/original/ab/cd/abcd.png' })
  const { requests, rows } = await runImport(job, {
    fromUrl: () => ({ status: 400, body: { detail: 'Failed to fetch URL: HTTP 403' } }),
    upload: () => ok({ token: 'browser-tok' }),
    createPost: () => ok({ id: 100 }),
  }, { fetch })
  assert.deepEqual(fetched.map((entry) => entry.url), ['https://cdn.donmai.us/original/ab/cd/abcd.png'])
  assert.equal(fetched[0].options.credentials, 'include')
  assert.equal(requests.filter((request) => request.path === '/api/uploads/from-url').length, 0)
  assert.equal(requests.find((request) => request.path === '/api/posts' && request.method === 'POST').body.contentToken, 'browser-tok')
  assert.equal(rows[0].state, 'done')
})

// Keeps what arrived, as the server does. The connection is lost in the middle of the
// second piece, and once more before the answer to the last one is read.
function pieceServer() {
  const parts = []
  let puts = 0
  const received = () => parts.reduce((sum, part) => sum + part.size, 0)
  const pieces = (method, pathname, query, body) => {
    if (method === 'POST' && pathname === '/api/uploads/pieces') return ok({ id: 'up1', pieceSize: 16 * 1024 * 1024, received: 0, size: body.size })
    if (method === 'GET') return ok({ received: received() })
    if (method === 'POST' && pathname === '/api/uploads/pieces/up1/finish') return ok({ token: `whole-${received()}` })
    if (Number(query.get('offset')) !== received()) return { status: 409, body: { detail: { code: 'wrong_offset', received: received() } } }
    puts += 1
    parts.push(puts === 2 ? body.slice(0, 1000) : body)
    if (puts === 2 || received() === SIZE) throw new TypeError('Failed to fetch')
    return ok({ received: received() })
  }
  const SIZE = 40 * 1024 * 1024
  return { pieces, parts, SIZE }
}

test('a large original goes in pieces and goes on where a lost connection left it', async () => {
  const { pieces, parts, SIZE } = pieceServer()
  const bytes = new Uint8Array(SIZE).map((_, index) => (index * 31) >> 8)
  const fetch = async () => new Response(bytes, { headers: { 'content-type': 'video/mp4' } })
  const { requests, rows, sleeps } = await runImport(singleJob('7', { url: 'https://cdn.donmai.us/original/ab/cd/big.mp4' }), {
    pieces, createPost: () => ok({ id: 100 }),
  }, { fetch })
  assert.equal(rows[0].state, 'done', rows[0].texts.at(-1))
  assert.equal(creates(requests)[0].contentToken, `whole-${SIZE}`)
  assert.ok(Buffer.from(await new Blob(parts).arrayBuffer()).equals(Buffer.from(bytes)))
  assert.deepEqual(sleeps, [2000, 2000])
})

test('an original that the server takes long to fetch is asked for again', async () => {
  const run = (last) => {
    const outcomes = [{ done: false }, null, last]
    return runImport(singleJob('7'), {
      fromUrl: (body) => (body.mayAnswerLater ? { status: 202, body: { import: { id: 'i1' } } } : { status: 500, body: {} }),
      outcome: () => {
        const outcome = outcomes.shift()
        if (!outcome) throw new TypeError('Failed to fetch')
        return ok(outcome)
      },
      createPost: () => ok({ id: 100 }),
    })
  }
  const fetched = await run({ done: true, answer: { token: 'slow' } })
  assert.equal(fetched.rows[0].state, 'done', fetched.rows[0].texts.at(-1))
  assert.equal(creates(fetched.requests)[0].contentToken, 'slow')

  const refused = await run({ done: true, refusal: { status: 413, detail: 'The file is too large.' } })
  assert.equal(refused.rows[0].state, 'failed')
  assert.ok(refused.rows[0].texts.at(-1).includes('The file is too large.'))
})

test('a large original is saved by a job, and one that is there already is merged', async () => {
  const run = (last) => {
    const states = [{ status: 'publishing', overallProgress: 30 }, null, last]
    return runImport(singleJob('7'), {
      fromUrl: () => ok({ token: 'tok' }),
      version: '4.7.0', // so that what it merges with is in the request
      createPost: (body) => (body.mayAnswerLater ? { status: 202, body: { job: { id: 'j1', status: 'publishing' } } } : { status: 500, body: {} }),
      job: () => {
        const state = states.shift()
        if (!state) throw new TypeError('Failed to fetch')
        return ok(state)
      },
    })
  }
  const saved = await run({ status: 'completed', resultPostId: 50, metrics: {} })
  assert.equal(saved.rows[0].state, 'done', saved.rows[0].texts.at(-1))
  assert.ok(saved.rows[0].texts.includes('Saving post… 30%'))
  assert.equal(creates(saved.requests).length, 1)

  const known = await run({ status: 'failed', error: { code: 'duplicate_post', message: 'x', postId: 50, deleted: false } })
  assert.equal(known.rows[0].state, 'done', known.rows[0].texts.at(-1))
  assert.ok(known.requests.find((request) => request.method === 'PUT' && request.path === '/api/posts/50').body.tags.includes('of_library'))

  const failed = await run({ status: 'failed', error: { code: 'publish_failed', message: 'The disk is full.' } })
  assert.equal(failed.rows[0].state, 'failed')
  assert.ok(failed.rows[0].texts.at(-1).includes('The disk is full.'))
})

test('a Danbooru original Cloudflare refuses to the extension is read back from a background tab', async () => {
  const url = 'https://cdn.donmai.us/original/ab/cd/abcf.png'
  const fetch = async (target) => (target.startsWith('data:')
    ? new Response(new Uint8Array([9, 9]), { headers: { 'content-type': 'image/png' } })
    : new Response('challenge', { status: 403 }))
  const opened = []
  const removed = []
  const tabs = {
    create: async (options) => { opened.push(options); return { id: 5, status: 'loading' } },
    get: async () => ({ id: 5, status: 'complete' }),
    remove: async (id) => { removed.push(id) },
    onUpdated: { addListener() {}, removeListener() {} },
  }
  const scripting = { executeScript: async () => [{ result: { ok: true, dataUrl: 'data:image/png;base64,CQk=' } }] }
  const job = singleJob('9', { url })
  const { requests, rows } = await runImport(job, {
    fromUrl: () => ({ status: 400, body: { detail: 'Failed to fetch URL: HTTP 403' } }),
    upload: () => ok({ token: 'tab-tok' }),
    createPost: () => ok({ id: 102 }),
  }, { fetch, tabs, scripting })
  assert.equal(JSON.stringify(opened), JSON.stringify([{ url, active: false }]))
  assert.equal(JSON.stringify(removed), '[5]')
  assert.equal(requests.filter((request) => request.path === '/api/uploads/from-url').length, 0)
  assert.equal(requests.find((request) => request.path === '/api/posts' && request.method === 'POST').body.contentToken, 'tab-tok')
  assert.equal(rows[0].state, 'done')
})

test('a Danbooru original the extension cannot reach at all falls back to the backend', async () => {
  const fetch = async () => { throw new TypeError('Failed to fetch') }
  const job = singleJob('8', { url: 'https://cdn.donmai.us/original/ab/cd/abce.png' })
  const { requests, rows } = await runImport(job, {
    fromUrl: () => ok({ token: 'backend-tok' }),
    upload: () => ok({ token: 'unused' }),
    createPost: () => ok({ id: 101 }),
  }, { fetch })
  assert.equal(requests.filter((request) => request.path === '/api/uploads/from-url').length, 1)
  assert.equal(rows[0].state, 'done')
})

test('a busy NekoBooru is waited for as long as it says, and the booru is not blamed', async () => {
  let calls = 0
  const { sleeps, rows } = await runImport(singleJob('5', {}), {
    fromUrl: () => (calls++ ? ok({ token: 'tok' }) : {
      status: 503,
      headers: { 'Retry-After': '15' },
      body: { detail: { code: 'server_busy', message: 'The server is busy.', retryAfter: 15 } },
    }),
    createPost: () => ok({ id: 100 }),
  })
  assert.deepEqual(sleeps, [15000])
  assert.ok(rows[0].texts.includes('NekoBooru asked to slow down · retrying in 15 s…'))
  assert.equal(rows[0].state, 'done')
})

test('a Pixiv animation is saved before its AI tags, and its row tells when they are there', async () => {
  const states = ['waiting', 'done']
  const asked = []
  const job = {
    kind: 'pixiv', artworkId: '5', title: 'x', isUgoira: true, groupTag: 'pixiv_5',
    media: [mediaFor('5', { type: 'ugoira', index: 0, frames: [{ file: '0.jpg', delay: 80 }] })],
  }
  const { requests, rows } = await runImport(job, {
    fromUrl: () => ok({ token: 'tok' }),
    createPost: () => ok({ id: 100, tagging: 'waiting' }),
    tagging: (ids) => { asked.push(ids); return ok({ posts: { 100: { state: states.shift(), message: '' } } }) },
  })
  assert.equal(creates(requests)[0].tagAfterwards, true)
  assert.deepEqual(asked, ['100', '100'])
  assert.deepEqual(rows[0].texts.slice(-2), ['Imported · AI tags follow · post #100', 'Imported · AI tags saved · post #100'])
})

test('a Pixiv post that is there already waits for its AI tags like a new one', async () => {
  const job = { kind: 'pixiv', artworkId: '5', title: 'x', groupTag: 'pixiv_5', media: [mediaFor('5')] }
  const routes = {
    fromUrl: () => ok({ token: 'tok' }),
    createPost: () => ({ status: 409, body: { detail: { code: 'duplicate_post', postId: 50, post: { id: 50, tags: [] } } } }),
    tagLater: () => ok({ posts: { 50: { state: 'waiting', message: null } } }),
    tagging: () => ok({ posts: { 50: { state: 'done', message: null } } }),
  }
  const { requests, rows } = await runImport(job, routes)
  assert.deepEqual(requests.find((request) => request.path === '/api/posts/tagging' && request.body).body, { postIds: [50], profile: 'pixiv_import' })
  assert.equal(requests.some((request) => request.path.endsWith('/auto-tags/apply')), false)
  assert.deepEqual(rows[0].texts.slice(-2), ['Already existed · AI tags follow · post #50', 'Already existed · AI tags saved · post #50'])

  const older = await runImport(job, { ...routes, tagLater: () => ({ status: 405, body: { detail: 'Method Not Allowed' } }) })
  assert.deepEqual(older.requests.at(-1), { method: 'POST', path: '/api/posts/50/auto-tags/apply', body: { profile: 'pixiv_import' } })
  assert.equal(older.rows[0].texts.at(-1), 'Already existed · AI tags saved · post #50')
})

test('what the server refuses is said in words', async () => {
  const { rows } = await runImport(singleJob('5', {}), {
    fromUrl: () => ok({ token: 'tok' }),
    createPost: () => ({ status: 403, body: { detail: { code: 'file_blocked', message: 'blocked' } } }),
  })
  assert.equal(rows[0].texts.at(-1), 'An admin has blocked this file on this server.')
})

const member = (serverLibrary, may = {}) => ({ username: 'momo', serverLibrary, may })
const creates = (requests) => requests.filter((request) => request.method === 'POST' && request.path === '/api/posts').map((request) => request.body)

test('imports go to the library chosen before, asked of the server only once', async () => {
  const stored = { uploadLibrary: 'server' }
  const routes = {
    me: member({ name: 'gallery', mayAdd: true, mustAdd: false }),
    fromUrl: () => ok({ token: 'tok' }),
    createPost: () => ok({ id: 100 }),
  }
  const first = await runImport(singleJob('5', {}), routes, { stored })
  const second = await runImport(singleJob('6', {}), routes, { stored })
  assert.equal(creates(first.requests)[0].library, 'server')
  assert.equal(first.place[0].children[1].value, 'server')
  assert.match(first.rows[0].texts.at(-1), /^Imported to the server library/)
  assert.equal(creates(second.requests)[0].library, 'server')
  assert.equal(second.requests.filter((request) => request.path === '/api/auth/me').length, 0)
})

test('who has to share is told so instead of asked', async () => {
  const { requests, place } = await runImport(singleJob('5', {}), {
    me: member({ name: 'gallery', mayAdd: true, mustAdd: true }),
    fromUrl: () => ok({ token: 'tok' }),
    createPost: () => ok({ id: 100 }),
  })
  assert.deepEqual(Array.from(place, (node) => node.textContent), ['Everyone on this server will see this.'])
  assert.equal(creates(requests)[0].library, 'server')
})

test('nothing more is sent once the server says everyone has to share', async () => {
  const stored = {}
  const { requests, rows } = await runImport(searchJob([mediaFor('21'), mediaFor('22')]), {
    me: member(null),
    fromUrl: () => ok({ token: 'tok' }),
    createPost: () => ({ status: 409, body: { detail: { code: 'must_share', message: 'x' } } }),
  }, { stored })
  assert.equal(creates(requests).length, 1)
  assert.equal(creates(requests)[0].library, 'mine')
  assert.deepEqual(rows.map((row) => row.state), ['failed', 'failed'])
})

test("somebody else's post in the server library is left as it is", async () => {
  const { requests, rows } = await runImport(singleJob('5', {}), {
    me: member({ name: 'gallery', mayAdd: true, mustAdd: true }),
    search: (q) => ok({ results: [{ id: 50, tags: [q], sharedBy: 'gallery', canEdit: false, inServerLibrary: true }] }),
    fromUrl: () => ok({ token: 'tok' }),
    createPost: () => ({ status: 409, body: { detail: { code: 'duplicate_post', postId: 50, post: { id: 50, tags: [], canEdit: false } } } }),
  })
  assert.equal(requests.some((request) => request.method === 'PUT'), false)
  assert.equal(rows[0].texts.at(-1), 'Already in the server library · left as it is · post #50')
})

// A post of another NekoBooru as its public API gives it; `extra` is what it may lie about.
const published = (extra = {}) => ({
  id: 31,
  rating: 'sketchy',
  tags: [{ name: 'miyu_blue_archive', displayName: 'miyu (blue archive)', category: 'character' }],
  source: null,
  fileUrl: '/api/public/v1/boorus/cats/media/posts/ab.png',
  ...extra,
})
const { nekobooruImportJob } = require('./site-import-nekobooru.js')
const CATS_POST = 'https://cats.test/b/cats?post=31'
const catsJob = () => nekobooruImportJob({ postId: '31' }, CATS_POST)

test("another NekoBooru's post comes by our server when the booru is saved there", async () => {
  const { requests, rows } = await runImport(catsJob(), {
    boorus: [{ id: 4, title: 'Cats', address: 'https://cats.test/b/cats', state: 'ok' }],
    post: published(),
    createPost: () => ok({ id: 100 }),
  }, { fetch: async () => { throw new Error('the booru is not asked from here') } })
  assert.deepEqual(requests.find((request) => request.path === '/api/uploads/from-booru').body, { booruId: 4, postId: 31, mayAnswerLater: true })
  assert.deepEqual(creates(requests)[0], {
    contentToken: 'relayed',
    mayAnswerLater: true,
    safety: 'sketchy',
    tags: ['miyu_blue_archive'],
    tagCategories: { miyu_blue_archive: 'character' },
    tagDisplayNames: { miyu_blue_archive: 'miyu (blue archive)' },
    source: CATS_POST,
    autoTag: false,
    autoTagProfile: 'gelbooru_import',
  })
  assert.equal(rows[0].state, 'done')
})

test("another NekoBooru's post comes from its public address when the booru is not saved", async () => {
  const asked = []
  const fetch = async (url, options) => {
    asked.push([url, options.credentials])
    return new Response(JSON.stringify(published({ rating: 'fine' })))
  }
  const { requests } = await runImport(catsJob(), {
    fromUrl: () => ok({ token: 'tok' }), createPost: () => ok({ id: 100 }),
  }, { fetch })
  assert.deepEqual(asked, [['https://cats.test/api/public/v1/boorus/cats/posts/31', 'omit']])
  assert.equal(requests.find((request) => request.path === '/api/uploads/from-url').body.url, `https://cats.test${published().fileUrl}`)
  assert.equal(creates(requests)[0].safety, 'unsafe')
})

test('security: a booru cannot name a file of another server, nor a page a post it does not show', async () => {
  for (const fileUrl of ['http://127.0.0.1:8772/api/public/x.png', '//evil.test/api/public/x.png', '/api/posts', '/api/public/../admin/users', 'javascript:1']) {
    const { requests, status } = await runImport(catsJob(), {}, { fetch: async () => new Response(JSON.stringify(published({ fileUrl }))) })
    assert.match(status, /did not name a file of its own/, fileUrl)
    assert.equal(requests.some((request) => request.path.startsWith('/api/uploads')), false)
  }
  assert.throws(() => nekobooruImportJob({ postId: '32' }, CATS_POST), /Open a post/)
  assert.throws(() => nekobooruImportJob({ postId: '31' }, 'https://cats.test/other?post=31'), /Open a post/)
})

;(async () => {
  for (const { name, run } of tests) {
    try {
      await run()
    } catch (error) {
      console.error(`FAIL ${name}`)
      throw error
    }
  }
  console.log(`site-import.test.js: ${tests.length} passed`)
})().catch((error) => {
  console.error(error)
  process.exitCode = 1
})
