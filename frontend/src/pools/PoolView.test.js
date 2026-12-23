// @vitest-environment jsdom
import { flushPromises, mount } from '@vue/test-utils'
import { createPinia } from 'pinia'
import { createMemoryHistory, createRouter } from 'vue-router'
import { expect, it, vi } from 'vitest'

const POOL = { id: 3, name: 'Cats', postCount: 1, posts: [{ id: 7, filename: 'cat.png', thumbUrl: '/thumb/7.jpg', width: 4, height: 3 }] }

vi.mock('../api', () => {
  const api = { getPool: vi.fn(async () => POOL), reorderPool: vi.fn() }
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

it('asks for new links, and nothing else, once those to the image CDN have run out', async () => {
  const at = (thumbUrl) => ({ ...POOL, posts: [{ ...POOL.posts[0], thumbUrl }] })
  api.getPool.mockResolvedValueOnce(at('https://pics.example/old/7.jpg'))
  const wrapper = await mountPool()
  api.getPool.mockResolvedValueOnce(at('https://pics.example/new/7.jpg'))
  await wrapper.get('.pool-post img').trigger('error')
  await flushPromises()
  expect(wrapper.get('.pool-post img').attributes('src')).toBe('https://pics.example/new/7.jpg')
})

it('says so when the new order was not saved, and shows the one that holds', async () => {
  const posts = [7, 8].map((id) => ({ ...POOL.posts[0], id }))
  api.getPool.mockResolvedValueOnce({ ...POOL, posts })
  api.reorderPool.mockRejectedValueOnce(new Error('Pool not found'))
  const alert = vi.spyOn(window, 'alert').mockImplementation(() => {})
  const wrapper = await mountPool()
  const shown = () => wrapper.findAll('.pool-post a').map((link) => link.attributes('href'))

  await wrapper.findAll('.pool-post')[1].trigger('dragstart')
  await wrapper.findAll('.pool-post')[0].trigger('drop')
  expect(api.reorderPool).toHaveBeenCalledWith(3, [8, 7])
  await flushPromises()
  expect(alert).toHaveBeenCalledWith('The new order was not saved: Pool not found')
  expect(shown()).toEqual(['/post/7', '/post/8'])
})
