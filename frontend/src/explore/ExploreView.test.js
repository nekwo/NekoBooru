// @vitest-environment jsdom
// Adding, ordering and following other people's boorus: the real app and its real API
// calls, with only the server faked.
import { flushPromises } from '@vue/test-utils'
import { beforeAll, beforeEach, expect, it, vi } from 'vitest'

// Loading the whole app takes its time on a busy computer.
vi.setConfig({ hookTimeout: 60_000, testTimeout: 60_000 })
const patient = { timeout: 20_000 }

const LAKES = 'https://lakes.example/b/lake'
const saved = (id, title, more) => ({ id, source: `nb${id}`, address: `https://${title.toLowerCase()}.example/b/a`, host: `${title.toLowerCase()}.example`, name: 'a', title, private: false, order: id, state: 'ok', ...more })
const row = (id) => ({ id, extension: '.png', width: 4, height: 3, rating: 'safe', tags: [], source: null, fileUrl: `/api/boorus/1/media/posts/${id}.png`, thumbUrl: `/api/boorus/1/media/thumbs/${id}.jpg` })

let boorus
let asked
let answers
const refuse = (status, code) => [status, { detail: { code, message: code } }]

const page = () => document.querySelector('#app')
const button = (text) => [...page().querySelectorAll('button')].find((one) => one.textContent.trim() === text)
const calls = (call) => asked.filter((one) => one.call === call)
let router
let useAuthStore

async function visit(address) {
  await router.push(address)
  await vi.dynamicImportSettled()
  await flushPromises()
}

beforeAll(async () => {
  vi.stubGlobal('scrollTo', vi.fn())
  vi.stubGlobal('fetch', vi.fn(async (url, { method = 'GET', body } = {}) => {
    const call = `${method} ${new URL(url, 'http://neko.test').pathname.replace(/^\/api/, '')}`
    asked.push({ call, body: body && JSON.parse(body) })
    const answer = answers[call]
    const [status, content] = typeof answer?.[0] === 'number' ? answer : [answer ? 200 : 404, answer ?? { detail: 'Not found' }]
    return new Response(JSON.stringify(typeof content === 'function' ? content(JSON.parse(body || '{}')) : content), { status })
  }))
  asked = []
  answers = { 'GET /auth/me': { id: 1, username: 'neko', canBrowseBoorus: false } }
  document.body.innerHTML = '<div id="app"></div>'
  window.history.replaceState(null, '', '/terms')
  await import('../main.js')
  router = (await import('../app')).router
  useAuthStore = (await import('../account')).useAuthStore
  await router.isReady()
})

beforeEach(async () => {
  asked = []
  boorus = [saved(1, 'Lakes'), saved(2, 'Hills')]
  answers = {
    'GET /auth/status': { hasUsers: true },
    'GET /posts': { results: [{ ...row(9), safety: 'safe' }], total: 1, page: 1, pages: 1 },
    'GET /boorus': [200, () => ({ boorus })],
    'GET /boorus/1/posts': { posts: [row(5), row(6)], total: 2, page: 1, pages: 1 },
    'GET /boorus/2/posts': refuse(502, 'booru_unreachable'),
    'POST /boorus/preview': { address: LAKES, title: '<b>Lakes</b>', posts: 3, samples: [{ thumbUrl: '/api/boorus/preview/p1/1.jpg' }] },
    'POST /boorus': [200, () => { boorus = [...boorus, saved(3, 'Woods')]; return boorus.at(-1) }],
    'PUT /boorus/order': { ok: true },
    'GET /boorus/follows': { follows: [{ id: 4, booruId: 1, q: 'cat', newCount: 2, checkedAt: '2026-01-02T03:04:05', problem: null }] },
    'GET /boorus/find': { listed: [{ address: LAKES, title: 'Woods', note: '', adult: false }], neighbours: [] },
    'GET /boorus/hidden': { boorus: [] },
    'POST /boorus/hidden': { ok: true },
    'DELETE /boorus/hidden': { ok: true },
    'GET /boorus/new': { posts: [{ ...row(6), follow: 4 }], total: 1, page: 1, pages: 1 },
    'POST /boorus/new/seen': { ok: true },
  }
  useAuthStore().user = { id: 1, username: 'neko', canBrowseBoorus: true }
  await router.push('/terms')
})

it('only looks at a booru a link names, and adds it with a click', async () => {
  await visit(`/explore?add=${encodeURIComponent(LAKES)}`)
  expect(calls('POST /boorus/preview').map(({ body }) => body)).toEqual([{ address: LAKES }])
  expect(page().querySelector('.booru-preview h3').textContent).toBe('<b>Lakes</b>')
  expect(calls('POST /boorus')).toEqual([])

  button('Add to my boorus').click()
  await flushPromises()
  expect(calls('POST /boorus').map(({ body }) => body)).toEqual([{ address: LAKES }])
  expect([...page().querySelectorAll('.entries h2')].map((one) => one.textContent)).toEqual(['Lakes', 'Hills', 'Woods'])
  expect(page().querySelector('.mine [role="status"] a').getAttribute('href')).toBe('/?sources=nb3')
  expect(router.currentRoute.value.fullPath).toBe('/explore')
})

it('searches one booru from its shelf, for that view only', async () => {
  const cards = () => page().querySelectorAll('.remote-card').length
  await visit('/explore')
  page().querySelector('.entries a.btn[href="/?sources=nb1"]').click()
  await vi.waitFor(() => expect(cards()).toBe(2), patient)
  expect(page().querySelector('.only-boorus').textContent).toContain('You see only posts from Lakes, not your own.')

  // Another search on the page stays there, and a reload opens the same address.
  const box = page().querySelector('.search-bar input')
  box.value = 'cat'
  box.dispatchEvent(new Event('input'))
  box.dispatchEvent(new KeyboardEvent('keydown', { key: 'Enter' }))
  await vi.waitFor(() => expect(router.currentRoute.value.fullPath).toBe('/?q=cat&sources=nb1'), patient)

  await visit('/tags')
  await visit('/')
  expect(page().querySelector('.only-boorus, .remote-section')).toBeNull()
  expect(page().querySelector('.result-count').textContent).toBe('1 posts found')
  expect(localStorage.getItem('nekobooru.remoteSources')).toBeNull()

  // Back shows the booru again; its button leads to the own posts.
  router.go(-2)
  await vi.waitFor(() => expect(cards()).toBe(2), patient)
  button('Show my posts').click()
  await vi.waitFor(() => expect(page().querySelector('.remote-section')).toBeNull(), patient)
  expect(router.currentRoute.value.fullPath).toBe('/')
})

it('passes on an invite link whole, with the code no server was sent in an address', async () => {
  await visit('/explore?add=https%3A%2F%2Flakes.example%2Finvite#s3cret')
  expect(calls('POST /boorus/preview').map(({ body }) => body)).toEqual([{ address: 'https://lakes.example/invite#s3cret' }])
})

it('shows the newest pictures of each booru, says which does not answer, and keeps a new order', async () => {
  await visit('/explore')
  const shelves = () => [...page().querySelectorAll('.entries > li')]
  await vi.waitFor(() => expect(shelves()[0].querySelectorAll('.strip-picture')).toHaveLength(2), patient)
  await vi.waitFor(() => expect(shelves()[1].textContent).toContain('It does not answer.'), patient)

  shelves()[1].querySelector('[aria-label="Move Hills up"]').click()
  await flushPromises()
  expect(calls('PUT /boorus/order').map(({ body }) => body)).toEqual([{ ids: [2, 1] }])
  expect(shelves().map((one) => one.querySelector('h2').textContent)).toEqual(['Hills', 'Lakes'])

  shelves()[1].querySelector('.strip-picture').click()
  await vi.waitFor(() => expect(router.currentRoute.value.fullPath).toBe('/booru/nb1/5'), patient)
})

it('shows what is new in the searches you follow until you have seen it', async () => {
  await visit('/explore/new')
  expect(page().querySelector('.follows').textContent).toContain('2 new')
  expect(page().querySelector('.tile-open').getAttribute('href')).toBe('/booru/nb1/6')
  answers['GET /boorus/new'] = { posts: [], total: 0, page: 1, pages: 0 }
  button('I have seen all of these').click()
  await flushPromises()
  expect(calls('POST /boorus/new/seen').map(({ body }) => body)).toEqual([{ followId: null }])
  expect(page().textContent).toContain('You have seen everything that is new.')
})

it('hides a booru nobody wants to be shown, and shows it again, also on a later visit', async () => {
  await visit('/explore/find')
  button('Hide').click()
  await flushPromises()
  expect(calls('POST /boorus/hidden').map(({ body }) => body)).toEqual([{ address: LAKES, everyone: false }])
  expect(page().textContent).toContain('“Woods” is hidden.')

  answers['GET /boorus/hidden'] = { boorus: [{ address: LAKES, everyone: false }] }
  answers['GET /boorus/find'] = { listed: [], neighbours: [] }
  await visit('/explore')
  await visit('/explore/find')
  button('Show again').click()
  await flushPromises()
  expect(calls('DELETE /boorus/hidden').map(({ body }) => body)).toEqual([{ address: LAKES, everyone: false }])
})

it('opens the page of a booru that is on this server, instead of asking for it from outside', async () => {
  answers['GET /boorus/find'] = { here: [{ address: '/b/cats', title: 'Cats', note: '', adult: false }], listed: [], neighbours: [] }
  await visit('/explore/find')
  expect(page().querySelector('.entries .btn').getAttribute('href')).toBe('/b/cats')
  expect(button('Look at it')).toBeUndefined()
})

it('goes on to the address of the browser extension once somebody has signed in', async () => {
  const signIn = async () => {
    expect(router.currentRoute.value.name).toBe('login')
    answers['GET /auth/me'] = { id: 1, username: 'neko', canBrowseBoorus: true }
    answers['POST /auth/login'] = { id: 1, username: 'neko' }
    page().querySelector('form').dispatchEvent(new Event('submit'))
    await flushPromises()
  }
  useAuthStore().user = null
  await visit('/explore?add=https%3A%2F%2Flakes.example%2Finvite#s3cret')
  await signIn()
  await vi.waitFor(() => expect(calls('POST /boorus/preview').map(({ body }) => body)).toEqual([{ address: 'https://lakes.example/invite#s3cret' }]), patient)

  useAuthStore().user = null
  await visit('/?q=cat&sources=nb1')
  await signIn()
  await vi.waitFor(() => expect(page().querySelectorAll('.remote-card')).toHaveLength(2), patient)
  expect(router.currentRoute.value.query).toMatchObject({ q: 'cat', sources: 'nb1' })
})

it('asks nothing for an account that may not browse boorus, says why, and leaves an invite unused', async () => {
  useAuthStore().user = { id: 1, username: 'neko', isAdmin: true, canBrowseBoorus: false }
  await visit('/explore?add=https%3A%2F%2Flakes.example%2Finvite#s3cret')
  expect(page().querySelector('.explore-off').textContent).toContain('Turn on “Enable booru search”')
  expect(page().querySelector('.explore-off').textContent).toContain('It still works')
  expect(asked.filter(({ call }) => call.includes('/boorus'))).toEqual([])
})
