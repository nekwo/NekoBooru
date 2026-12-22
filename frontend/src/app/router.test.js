// @vitest-environment jsdom
import { createPinia, setActivePinia } from 'pinia'
import { expect, it, vi } from 'vitest'

vi.mock('../api', () => {
  const api = { logout: vi.fn(async () => ({})), getAuthStatus: vi.fn(async () => ({ hasUsers: true })) }
  return { api, default: api }
})

import { useAuthStore } from '../account'
import { usePostsStore } from '../posts'
import router from './router.js'

it('signing out leaves none of the account\'s posts or searches for the next one', async () => {
  setActivePinia(createPinia())
  const auth = useAuthStore()
  auth.user = { id: 1, username: 'neko' }
  auth.resolved = true
  const posts = usePostsStore()
  posts.setQuery('private_tag')
  posts.rememberGrid([{ id: 7 }, { id: 8 }])
  expect(posts.knownPost(7)).toEqual({ id: 7 })

  await auth.logout()
  await router.push({ name: 'login' })
  expect(posts.knownPost(7)).toBeNull()
  expect(posts.gridNeighbors(7)).toEqual({ prev: null, next: null })
  expect(posts.query).toBe('')
})
