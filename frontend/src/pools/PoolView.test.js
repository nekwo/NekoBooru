// @vitest-environment jsdom
import { flushPromises, mount } from '@vue/test-utils'
import { createPinia } from 'pinia'
import { createMemoryHistory, createRouter } from 'vue-router'
import { expect, it, vi } from 'vitest'

const POOL = { id: 3, name: 'Cats', postCount: 1, posts: [{ id: 7, filename: 'cat.png', thumbUrl: '/thumb/7.jpg', width: 4, height: 3 }] }

vi.mock('../api', () => {
  const api = { getPool: vi.fn(async () => POOL) }
  return { api, default: api }
})

import api from '../api'
import PoolView from './PoolView.vue'

async function mountPool() {
  const router = createRouter({
    history: createMemoryHistory(),
    routes: [{ path: '/pool/:id', component: PoolView }, { path: '/post/:id', component: { template: '<div />' } }],
  })
  router.push('/pool/3')
  await router.isReady()
  const wrapper = mount(PoolView, { global: { plugins: [createPinia(), router] } })
  await flushPromises()
  return wrapper
}

it('only shows a pool somebody shares, and lets you change your own', async () => {
  const own = await mountPool()
  expect(own.findAll('button').map((button) => button.text())).toEqual(['Edit', 'Delete Pool', '×'])

  api.getPool.mockResolvedValueOnce({ ...POOL, sharedBy: 'alice', canEdit: false })
  const shared = await mountPool()
  expect(shared.text()).toContain('Shared by alice')
  expect(shared.findAll('button')).toHaveLength(0)
  expect(shared.get('.pool-post').attributes('draggable')).toBe('false')
})
