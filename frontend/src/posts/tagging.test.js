// @vitest-environment jsdom
import { flushPromises, mount } from '@vue/test-utils'
import { createPinia, setActivePinia } from 'pinia'
import { afterEach, beforeEach, expect, it, vi } from 'vitest'

vi.mock('../api', () => {
  const api = { getTagging: vi.fn(), retryTagging: vi.fn(), getPost: vi.fn() }
  return { api, default: api }
})

import api from '../api'
import PostGrid from './PostGrid.vue'
import TaggingNote from './TaggingNote.vue'
import { useTaggingStore } from './tagging.js'

const post = (id, tags = []) => ({
  id, tags, extension: '.png', filename: `${id}.png`, thumbUrl: `/t/${id}.jpg`, createdAt: new Date().toISOString(),
})
const says = (states) => api.getTagging.mockResolvedValue({ posts: states })

beforeEach(() => {
  vi.useFakeTimers()
  vi.clearAllMocks()
  setActivePinia(createPinia())
})
afterEach(() => vi.useRealTimers())

it('marks the posts of a grid that wait for the AI, and asks again only for those', async () => {
  says({ 1: { state: 'waiting', message: null }, 2: { state: 'failed', message: 'No model.' } })
  const old = { ...post(4), createdAt: '2020-01-01T00:00:00' }
  const grid = mount(PostGrid, { props: { posts: [post(1), post(2), post(3), old] }, global: { mocks: { $router: {} } } })
  await flushPromises()
  expect(api.getTagging).toHaveBeenLastCalledWith([1, 2, 3])
  const badges = grid.findAll('.tagging-badge')
  expect(badges.map((badge) => badge.text())).toEqual(['Tagging', 'Not tagged'])
  expect(badges[1].attributes('aria-label')).toContain('No model.')

  says({})
  await vi.advanceTimersByTimeAsync(2000)
  expect(api.getTagging).toHaveBeenLastCalledWith(['1'])
  expect(grid.findAll('.tagging-badge')).toHaveLength(1)
  await vi.advanceTimersByTimeAsync(60_000)
  expect(api.getTagging).toHaveBeenCalledTimes(2)
})

it('says that tags are coming, hands on the post once it has them, and tries again what failed', async () => {
  const tagging = useTaggingStore()
  tagging.follow(7, 'waiting')
  const note = mount(TaggingNote, { props: { postId: 7 } })
  expect(note.text()).toContain('Its tags appear here by themselves.')

  says({ 7: { state: 'waiting', message: 'The AI worker does not answer.' } })
  await vi.advanceTimersByTimeAsync(2000)
  expect(note.text()).toBe('Waiting for the AI. The AI worker does not answer. Its tags appear here by themselves.')

  says({ 7: { state: 'failed', message: 'The worker is offline.' } })
  await vi.advanceTimersByTimeAsync(3000)
  expect(note.text()).toContain('The worker is offline.')
  api.retryTagging.mockResolvedValueOnce({ posts: { 7: { state: 'waiting', message: null } } })
  await note.get('button').trigger('click')
  await flushPromises()
  expect(api.retryTagging).toHaveBeenCalledWith([7])
  expect(note.text()).toContain('Waiting for the AI.')

  says({ 7: { state: 'done', message: null } })
  api.getPost.mockResolvedValueOnce(post(7, ['cat']))
  await vi.advanceTimersByTimeAsync(2000)
  expect(tagging.tagged.tags).toEqual(['cat'])
  expect(note.text()).toBe('')
})
