// @vitest-environment jsdom
// A visitor's whole visit, from the address they were given: the real app and its
// real API calls, with only the server faked.
import { flushPromises } from '@vue/test-utils'
import { beforeAll, beforeEach, expect, it, vi } from 'vitest'

const TAGS = [{ name: 'blue_hair', displayName: null, category: 'general', color: '#0075f8' }]
const post = (id, more) => ({
  id, extension: '.png', width: 4, height: 3, fileSize: 2048, rating: 'safe', tags: TAGS, createdAt: '2026-01-02T03:04:05',
  source: null, fileUrl: `/api/public/v1/boorus/lake/media/posts/${id}.png`, thumbUrl: `/api/public/v1/boorus/lake/media/thumbs/${id}.jpg`, ...more,
})
const PAGES = [[post(3), post(2, { source: 'javascript:alert(1)' })], [post(1)]]

const asked = []
let refusal = null

function answerTo(url) {
  const { pathname, searchParams } = new URL(url, 'http://neko.test')
  if (refusal) return refusal
  if (pathname === '/api/public/v1/boorus/lake') return [200, { name: 'lake', title: 'Lakes', posts: 3, adult: false }]
  if (pathname === '/api/public/v1/boorus/lake/posts') {
    const found = searchParams.get('q') === 'dog' ? [] : PAGES[Number(searchParams.get('page')) - 1]
    return [200, { posts: found, total: found.length && 3, page: 1, pages: found.length && 2 }]
  }
  if (pathname === '/api/public/v1/boorus/lake/tags') return [200, { tags: [{ ...TAGS[0], count: 3 }] }]
  return [404, { detail: 'Not found' }]
}

const page = () => document.querySelector('#app')
const button = (text) => [...page().querySelectorAll('button')].find((one) => one.textContent.trim() === text)
const press = (key) => window.dispatchEvent(new KeyboardEvent('keydown', { key }))
let router

async function visit(address) {
  await router.push(address)
  await flushPromises()
}

beforeAll(async () => {
  vi.stubGlobal('scrollTo', vi.fn())
  Element.prototype.scrollIntoView = vi.fn()
  vi.stubGlobal('CSS', { escape: String })
  vi.stubGlobal('fetch', vi.fn(async (url, options) => {
    asked.push({ url, credentials: options?.credentials })
    const [status, body, headers] = answerTo(url)
    return new Response(JSON.stringify(body), { status, headers })
  }))
  document.body.innerHTML = '<div id="app"></div>'
  window.history.replaceState(null, '', '/b/lake')
  await import('../main.js')
  router = (await import('../app')).router
  await router.isReady()
  await vi.waitFor(() => expect(page().querySelectorAll('.tile-open')).toHaveLength(2))
})

beforeEach(() => { refusal = null })

it('opens for a stranger without asking who they are', () => {
  expect(page().querySelector('h1').textContent).toBe('Lakes')
  expect(document.title).toBe('Lakes')
  expect(page().querySelector('.logo')).toBeNull()
  expect(asked.map(({ url }) => url)).toEqual(['/api/public/v1/boorus/lake', '/api/public/v1/boorus/lake/posts?page=1&limit=60'])
  expect(asked.every(({ credentials }) => credentials === 'omit')).toBe(true)
})

it('shows one post, never runs what its owner typed, and goes on by keyboard to the next page', async () => {
  page().querySelector('[data-post="3"]').click()
  await flushPromises()
  expect(router.currentRoute.value.fullPath).toBe('/b/lake?post=3')
  const download = page().querySelector('.published-download')
  expect([download.getAttribute('href'), download.download]).toEqual(['/api/public/v1/boorus/lake/media/posts/3.png', '3.png'])

  // A server that has no time for the file now: no broken picture, and another try.
  page().querySelector('.published-media img').dispatchEvent(new Event('error'))
  await flushPromises()
  expect(page().querySelector('.published-media img')).toBeNull()
  expect(page().querySelector('.published-media [role="alert"]').textContent).toContain('The server may be busy')
  button('Try again').click()
  await flushPromises()
  expect(page().querySelector('.published-media img')).not.toBeNull()

  press('ArrowRight')
  await flushPromises()
  expect(page().querySelector('.published-facts').textContent).toContain('javascript:alert(1)')
  expect(page().querySelector('a[href^="javascript"]')).toBeNull()

  press('ArrowRight')
  await flushPromises()
  expect(router.currentRoute.value.fullPath).toBe('/b/lake?post=1&page=2')
  press('Escape')
  await flushPromises()
  expect([...page().querySelectorAll('.tile-open')].map((one) => one.dataset.post)).toEqual(['1'])
})

it('searches with suggestions, and says when nothing was found', async () => {
  const field = page().querySelector('input')
  field.value = 'miyu blu'
  field.dispatchEvent(new Event('input'))
  await vi.waitFor(() => expect(page().querySelectorAll('[role="option"]')).toHaveLength(1))
  page().querySelector('[role="option"]').click()
  await flushPromises()
  expect(router.currentRoute.value.fullPath).toBe('/b/lake?q=miyu+blue_hair')

  await visit('/b/lake?q=dog')
  expect(page().textContent).toContain('Nothing found for “dog”')
})

it('sends a visitor to their own NekoBooru, asked for once', async () => {
  const open = vi.spyOn(window, 'open').mockReturnValue(null)
  await visit('/b/lake')
  button('Add to my NekoBooru').click()
  await flushPromises()
  const field = page().querySelector('#own-nekobooru')
  const type = async (text) => {
    field.value = text
    field.dispatchEvent(new Event('input'))
    button('Go there').click()
    await flushPromises()
  }
  await type('javascript:alert(1)')
  expect(page().querySelector('.add-wrong')).not.toBeNull()
  await type('localhost:8772/explore')
  const there = `http://localhost:8772/explore?add=${encodeURIComponent(`${window.location.origin}/b/lake`)}`
  expect(open).toHaveBeenCalledExactlyOnceWith(there, '_blank', 'noopener,noreferrer')

  // An invite link goes there whole; its code is told to no server on the way.
  const before = asked.length
  await visit('/invite#s3cret')
  const link = [...page().querySelectorAll('a')].find((one) => one.textContent === 'Add to my NekoBooru')
  expect(link.getAttribute('href')).toBe(`http://localhost:8772/explore?add=${encodeURIComponent(`${window.location.origin}/invite`)}#s3cret`)
  expect(asked).toHaveLength(before)
})

it('tells apart no such booru and too many requests', async () => {
  await visit('/b/nobody')
  expect(page().textContent).toContain('There is no booru here')
  refusal = [429, { detail: { code: 'too_many_requests', message: 'Slow down.' } }, { 'Retry-After': '7' }]
  await visit('/b/other')
  expect(page().textContent).toContain('Too many requests')
  expect(button('Try again in 7 s').disabled).toBe(true)
})
