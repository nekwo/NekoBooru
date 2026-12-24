// @vitest-environment jsdom
import { flushPromises, mount } from '@vue/test-utils'
import { createPinia } from 'pinia'
import { createMemoryHistory, createRouter } from 'vue-router'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import App from './App.vue'
import { useAuthStore } from '../account/auth.js'

async function mountApp(user = null) {
  const router = createRouter({
    history: createMemoryHistory(),
    routes: [{ path: '/', name: 'home', component: { template: '<div class="page">page</div>' } }],
  })
  router.push('/')
  await router.isReady()
  const pinia = createPinia()
  useAuthStore(pinia).user = user
  const wrapper = mount(App, {
    attachTo: document.body,
    global: {
      plugins: [pinia, router],
      stubs: { SearchBar: true, SourcePicker: true, BackendStatus: true },
    },
  })
  await flushPromises()
  return wrapper
}

beforeEach(() => {
  localStorage.clear()
  document.documentElement.classList.remove('dark-mode')
})

afterEach(() => {
  document.body.innerHTML = ''
})

describe('App theme root', () => {
  it('puts the dark theme on the document root so body text and teleports use it', async () => {
    const wrapper = await mountApp()
    // body's colour and anything teleported to <body> resolve the palette
    // from <html>, so the theme class has to live there, not on #app.
    expect(document.documentElement.classList.contains('dark-mode')).toBe(true)

    await wrapper.find('.desktop-theme-toggle').trigger('click')
    expect(document.documentElement.classList.contains('dark-mode')).toBe(false)
    expect(localStorage.getItem('darkMode')).toBe('false')
    wrapper.unmount()
  })

  it('restores a saved light theme', async () => {
    localStorage.setItem('darkMode', 'false')
    const wrapper = await mountApp()
    expect(document.documentElement.classList.contains('dark-mode')).toBe(false)
    wrapper.unmount()
  })
})

describe('App notices', () => {
  const disk = { freeBytes: 2 ** 30, totalBytes: 2 ** 40, warning: 'The disk is nearly full.' }
  const answers = { '/api/admin/notices': { openReports: 2, waitingBoorus: 1, disk } }

  it('tells an admin, and nobody else, about open reports, boorus that wait and a disk that is nearly full', async () => {
    globalThis.fetch = vi.fn(async (url) => new Response(JSON.stringify(answers[url])))
    const other = await mountApp({ id: 2, username: 'alice', isAdmin: false })
    expect(fetch).not.toHaveBeenCalledWith('/api/admin/notices', expect.anything())
    other.unmount()

    const wrapper = await mountApp({ id: 1, username: 'neko', isAdmin: true })
    await vi.waitFor(() => expect(wrapper.get('.admin-notices').text()).toContain('The disk is nearly full.'))
    expect(wrapper.get('.admin-notices').text()).toContain('2 reported posts wait for an admin.')
    expect(wrapper.get('.admin-notices').text()).toContain('One booru waits for a place on this server’s list.')
    expect(wrapper.findAll('.admin-notices a').map((link) => link.attributes('href')))
      .toEqual(['/admin/reports', '/settings#booru-list', '/admin/users'])
    wrapper.unmount()
  })
})

describe('A library that is offered to you', () => {
  it('is told about on every page, until it is accepted or declined', async () => {
    const asked = []
    globalThis.fetch = vi.fn(async (url, { method = 'GET', body } = {}) => {
      asked.push([method, url, body && JSON.parse(body)])
      const answers = {
        '/api/auth/shares': { sharedWithMe: [], offeredToMe: ['alice', 'bob'] },
        '/api/auth/shares/declined': { sharedWithMe: ['alice'], offeredToMe: ['bob'] },
        '/api/auth/me': { id: 2, username: 'kim', isAdmin: false, sharedWithMe: ['alice'] },
      }
      return new Response(JSON.stringify(answers[url]))
    })
    const wrapper = await mountApp({ id: 2, username: 'kim', isAdmin: false })
    await vi.waitFor(() => expect(wrapper.findAll('.share-offers p')).toHaveLength(2))
    expect(wrapper.get('.share-offers').text()).toContain('alice wants to share a library with you. You see nothing of it until you accept.')

    await wrapper.get('.share-offers button').trigger('click')
    await vi.waitFor(() => expect(useAuthStore().user.sharedWithMe).toEqual(['alice']))
    expect(asked).toContainEqual(['PUT', '/api/auth/shares/declined', { username: 'alice', declined: false }])
    expect(wrapper.get('.share-offers').text()).not.toContain('alice')
    wrapper.unmount()
  })
})

describe('App header', () => {
  // It asks for things only an account may have, and the refusal would open the sign-in page
  // over the terms or the sign-up page.
  it('is not there for someone who is not signed in, not even while the first page opens', async () => {
    globalThis.fetch = vi.fn()
    const pinia = createPinia()
    useAuthStore(pinia).resolved = true
    const router = createRouter({ history: createMemoryHistory(), routes: [{ path: '/', component: { template: '<p />' } }] })
    const wrapper = mount(App, { global: { plugins: [pinia, router], stubs: { BackendStatus: true } } })
    await flushPromises()
    expect(wrapper.find('.app-header').exists()).toBe(false)
    expect(fetch).not.toHaveBeenCalled()
    wrapper.unmount()
  })
})

describe('App menu', () => {
  it('opens the favorites, and lights up either them or the posts', async () => {
    const wrapper = await mountApp({ id: 1, username: 'neko', isAdmin: false })
    const lit = () => wrapper.findAll('.main-nav .router-link-active').map((link) => link.text())
    expect(lit()).toEqual(['Posts'])

    await wrapper.findAll('.main-nav a').find((link) => link.text() === 'Favorites').trigger('click')
    await flushPromises()
    expect(wrapper.get('.main-nav .router-link-active').attributes('href')).toBe('/?q=fav:true&sources=nekobooru')
    expect(lit()).toEqual(['Favorites'])
    wrapper.unmount()
  })

  it('names the signed-in user', async () => {
    const wrapper = await mountApp()
    useAuthStore().user = { id: 1, username: 'neko', isAdmin: false }
    await flushPromises()
    expect(wrapper.get('.mobile-menu .mobile-menu-user').text()).toContain('neko')
    wrapper.unmount()
  })
})
