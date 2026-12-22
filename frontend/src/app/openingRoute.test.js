// @vitest-environment jsdom
import { flushPromises, mount } from '@vue/test-utils'
import { createPinia } from 'pinia'
import { createMemoryHistory, createRouter } from 'vue-router'
import { beforeEach, describe, expect, it, vi } from 'vitest'

vi.mock('../api', async () => {
  const { postsApi } = await vi.importActual('../api/posts.js')
  const api = { getPosts: postsApi.getPosts, getAutoTagSettings: vi.fn(async () => ({})), getAiModelDefaults: vi.fn(async () => ({})), getAutoTagRegistry: vi.fn(async () => ({})) }
  return { api, default: api }
})

import HomeView from '../gallery/HomeView.vue'
import { startOpeningRoute } from './openingRoute.js'

const answer = (tag) => ({ results: [{ id: 5, extension: '.png', width: 9, height: 9, tags: [tag], thumbUrl: `/thumb/${tag}.webp` }], total: 1, pages: 1 })

async function open(address) {
  window.history.replaceState(null, '', address)
  const router = createRouter({ history: createMemoryHistory(), routes: [{ path: '/', name: 'home', component: HomeView }] })
  startOpeningRoute(router)
  router.push(address)
  await router.isReady()
  const wrapper = mount(HomeView, { global: { plugins: [createPinia(), router] } })
  await flushPromises()
  return wrapper
}

describe('opening the app on the home grid', () => {
  beforeEach(() => localStorage.clear())

  it('shows the page that was asked for while the grid was still loading', async () => {
    localStorage.setItem('safetyFilter', JSON.stringify({ safe: true, sketchy: true, unsafe: false }))
    globalThis.fetch = vi.fn(async () => ({ ok: true, json: async () => answer('early') }))
    const wrapper = await open('/?q=cat+ears&page=2&limit=60&library=user:alice')
    expect(wrapper.get('.post-card img').attributes('src')).toBe('/thumb/early.webp')
    expect(fetch.mock.calls.map(([url]) => url)).toEqual(['/api/posts?q=cat%20ears%20-safety%3Aunsafe&page=2&limit=60&sort=date&order=desc&library=user%3Aalice'])
  })

  it('asks again when the early request was refused', async () => {
    globalThis.fetch = vi.fn()
      .mockResolvedValueOnce({ ok: false, status: 401, json: async () => ({ detail: 'Not signed in' }) })
      .mockResolvedValue({ ok: true, json: async () => answer('signed-in') })
    const wrapper = await open('/')
    expect(wrapper.get('.post-card img').attributes('src')).toBe('/thumb/signed-in.webp')
  })
})
