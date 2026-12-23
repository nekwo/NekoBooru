// @vitest-environment jsdom
import { flushPromises, mount } from '@vue/test-utils'
import { createPinia } from 'pinia'
import { createMemoryHistory, createRouter } from 'vue-router'
import { expect, it, vi } from 'vitest'

vi.mock('../api', () => {
  const api = { getPools: vi.fn() }
  return { api, default: api }
})

import api from '../api'
import PoolsView from './PoolsView.vue'

it('shows every pool, page by page, and says when they could not be loaded', async () => {
  vi.stubGlobal('scrollTo', vi.fn())
  vi.spyOn(console, 'error').mockImplementation(() => {})
  const router = createRouter({
    history: createMemoryHistory(),
    routes: [{ path: '/pools', component: PoolsView }, { path: '/pool/:id', component: { template: '<div />' } }],
  })
  router.push('/pools')
  await router.isReady()
  api.getPools.mockRejectedValueOnce(new Error('database is locked'))
  api.getPools.mockImplementation(async ({ page, limit }) => ({
    results: Array.from({ length: page < 2 ? limit : 5 }, (_, index) => ({ id: (page - 1) * limit + index + 1, name: `Pool ${(page - 1) * limit + index + 1}`, postCount: 0, createdAt: '2026-01-02T03:04:05' })),
    total: limit + 5,
  }))
  const wrapper = mount(PoolsView, { global: { plugins: [createPinia(), router] } })
  await flushPromises()
  expect(wrapper.text()).toContain('The pools could not be loaded.')
  expect(wrapper.text()).not.toContain('No pools yet')

  await wrapper.findAll('button').find((button) => button.text() === 'Try again').trigger('click')
  await flushPromises()
  expect(wrapper.findAll('.pool-card')).toHaveLength(20)
  await wrapper.findAll('.pagination button').at(-1).trigger('click')
  await flushPromises()
  expect(wrapper.findAll('.pool-card h3').map((name) => name.text())).toEqual(['Pool 21', 'Pool 22', 'Pool 23', 'Pool 24', 'Pool 25'])
  expect(router.currentRoute.value.query.page).toBe('2')
})
