// @vitest-environment jsdom
import { createPinia, setActivePinia } from 'pinia'
import { expect, it, vi } from 'vitest'

vi.mock('../api', () => {
  const api = { getPosts: vi.fn(), logout: vi.fn(async () => ({})), getAuthStatus: vi.fn(async () => ({ hasUsers: true })) }
  return { api, default: api }
})

import api from '../api'
import { useAuthStore } from '../account'
import { knownSites, useSavedBoorusStore } from '../boorus'
import { usePostsStore } from '../posts'
import router from './router.js'

it('signing out leaves none of the account\'s posts, searches or saved boorus for the next one', async () => {
  setActivePinia(createPinia())
  const auth = useAuthStore()
  auth.user = { id: 1, username: 'neko' }
  auth.resolved = true
  const posts = usePostsStore()
  posts.setQuery('private_tag')
  posts.rememberGrid([{ id: 7 }, { id: 8 }], { search: { query: 'private_tag', page: 1 }, total: 3, pages: 2 })
  let answer
  api.getPosts.mockImplementation(() => new Promise((resolve) => { answer = resolve }))
  const nextPage = posts.loadAhead(8, 1)
  expect(posts.knownPost(7)).toEqual({ id: 7 })

  useSavedBoorusStore().adopt([{ id: 7, source: 'nb7', title: 'Lakes', host: 'lakes.example', order: 0 }])
  expect(knownSites().map(({ id }) => id)).toContain('nb7')

  await auth.logout()
  await router.push({ name: 'login' })
  answer({ results: [{ id: 9 }], total: 3, pages: 2 })
  await nextPage
  expect(posts.knownPost(7)).toBeNull()
  expect(posts.knownPost(9)).toBeNull()
  expect(posts.gridNeighbors(7)).toEqual({ prev: null, next: null })
  expect(posts.query).toBe('')
  expect(knownSites().map(({ id }) => id)).not.toContain('nb7')
})

it('leads from an old address of a hosting page to one that is there while nobody else uses the server', async () => {
  setActivePinia(createPinia())
  const auth = useAuthStore()
  auth.user = { id: 1, username: 'neko', isAdmin: true, forOthers: false }
  auth.resolved = true
  for (const [address, there] of [['/admin/reports', '/admin/users'], ['/admin/blocked', '/admin/users'], ['/terms', '/']]) {
    await router.push(address)
    expect(router.currentRoute.value.path, address).toBe(there)
  }
  auth.user = { ...auth.user, forOthers: true }
  await router.push('/admin/reports')
  expect(router.currentRoute.value.path).toBe('/admin/reports')
})
