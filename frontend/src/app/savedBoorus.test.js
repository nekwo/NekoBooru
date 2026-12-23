// @vitest-environment jsdom
// A booru the account saved, used like the built-in ones: the real app and its real
// API calls, with only the server faked.
import { flushPromises } from '@vue/test-utils'
import { beforeAll, expect, it, vi } from 'vitest'

// Loading the whole app takes its time on a busy computer.
vi.setConfig({ hookTimeout: 60_000, testTimeout: 60_000 })
const patient = { timeout: 20_000 }

const SHA = 'a'.repeat(64)
const SAVED = { id: 7, kind: 'nekobooru', source: 'nb7', address: 'https://lakes.example/b/lake', host: 'lakes.example', name: 'lake', title: 'Lakes', adult: false, private: false, order: 0, state: 'ok' }
const row = (id, more) => ({
  id, extension: '.png', width: 4, height: 3, fileSize: 2048, rating: 'safe', createdAt: '2026-01-02T03:04:05', source: null,
  tags: [{ name: 'miyu_blue_archive', displayName: 'miyu (blue archive)', category: 'character', color: '#0a0' }],
  fileUrl: `/api/boorus/7/media/posts/${id}.png`, thumbUrl: `/api/boorus/7/media/thumbs/${id}.jpg`, ...more,
})

const asked = []
const answers = {
  'GET /api/auth/me': { id: 1, username: 'neko', canBrowseBoorus: true, serverLibrary: null },
  'GET /api/boorus': { boorus: [SAVED] },
  'GET /api/boorus/7/posts': { posts: [row(1, { sha256: SHA }), row(2, { rating: 'no idea', source: 'https://artist.example/2' })], total: 2, page: 1, pages: 1 },
  'GET /api/posts': { results: [], total: 0, pages: 0 },
  'POST /api/booru-search/in-library': { found: { 'nb7:1': { postId: 50, shared: false } } },
  'POST /api/uploads/from-booru': { token: 'tok' },
  'POST /api/posts': { id: 90, tags: [], safety: 'unsafe' },
}

const page = () => document.querySelector('#app')
const bodyOf = (call) => JSON.parse(asked.find((one) => one.call === call).body)
let router

beforeAll(async () => {
  vi.stubGlobal('scrollTo', vi.fn())
  Element.prototype.scrollIntoView = vi.fn()
  vi.stubGlobal('fetch', vi.fn(async (url, { method = 'GET', body } = {}) => {
    const { pathname, search } = new URL(url, 'http://neko.test')
    asked.push({ call: `${method} ${pathname}`, search: new URLSearchParams(search), body })
    const answer = answers[`${method} ${pathname}`]
    return new Response(JSON.stringify(answer || { detail: 'Not found' }), { status: answer ? 200 : 404 })
  }))
  // Kept by this browser from the last visit.
  localStorage.setItem('nekobooru.remoteSources', JSON.stringify(['nekobooru', 'nb7']))
  localStorage.setItem('nekobooru.remoteRatings', JSON.stringify({ nb7: { sketchy: false } }))
  document.body.innerHTML = '<div id="app"></div>'
  window.history.replaceState(null, '', '/?q=miyu fav:me OR')
  await import('../main.js')
  router = (await import('./index.js')).router
  await vi.waitFor(() => expect(page().querySelectorAll('.remote-card')).toHaveLength(2), patient)
})

it('is searched under its own title, with the ticks this browser kept', async () => {
  expect(page().querySelector('.remote-section h2').textContent).toBe('Lakes')
  const { search } = asked.find(({ call }) => call === 'GET /api/boorus/7/posts')
  expect(Object.fromEntries(search)).toEqual({ q: 'miyu OR', hide: 'sketchy', page: '1', limit: '42', sort: 'date', order: 'desc' })
  expect(page().querySelector('.section-notes').textContent).toContain('Ignored here: fav:me')
  // Known by its file, not by a tag.
  await vi.waitFor(() => expect(page().querySelectorAll('.library-badge')).toHaveLength(1), patient)
  expect(bodyOf('POST /api/booru-search/in-library')).toMatchObject({ keys: ['nb7:1', 'nb7:2'], sha256s: { 'nb7:1': SHA } })
})

it('is imported from through our server, with nothing in the library that names it', async () => {
  answers['POST /api/booru-search/in-library'] = { found: {} }
  page().querySelectorAll('.remote-card')[1].click()
  await vi.waitFor(() => expect(page().querySelector('.booru-import')).not.toBeNull(), patient)
  expect(router.currentRoute.value.fullPath).toBe('/booru/nb7/2')
  expect(page().querySelector('.booru-site-link').href).toBe('https://lakes.example/b/lake?post=2')
  page().querySelector('.booru-import').click()
  await vi.waitFor(() => expect(asked.some(({ call }) => call === 'POST /api/posts')).toBe(true), patient)
  expect(bodyOf('POST /api/uploads/from-booru')).toEqual({ booruId: 7, postId: 2, mayAnswerLater: true })
  expect(bodyOf('POST /api/posts')).toMatchObject({
    contentToken: 'tok',
    // A rating nobody understands counts as the strictest.
    safety: 'unsafe',
    source: 'https://artist.example/2',
    tags: ['miyu_blue_archive'],
    tagCategories: { miyu_blue_archive: 'character' },
    tagDisplayNames: { miyu_blue_archive: 'miyu (blue archive)' },
  })
  await flushPromises()
})
