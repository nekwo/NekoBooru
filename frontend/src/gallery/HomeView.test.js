// @vitest-environment jsdom
import AI_MODEL_REGISTRY from '../ai/aiModelRegistry.fixture.json'
import { flushPromises, mount } from '@vue/test-utils'
import { createPinia } from 'pinia'
import { createMemoryHistory, createRouter } from 'vue-router'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

vi.mock('../api', async () => {
  const { postsApi } = await vi.importActual('../api/posts.js')
  const api = {
    getPosts: postsApi.getPosts, // Answered by each test's fetch.
    getAutoTagSettings: vi.fn(async () => ({})),
    getAiModelDefaults: vi.fn(async () => ({ modelDefaults: {} })),
    getAutoTagRegistry: vi.fn(async () => AI_MODEL_REGISTRY),
    getPostAiAnalysis: vi.fn(async () => ({ results: [] })),
    bulkDeletePosts: vi.fn(async (ids) => ({ deleted: ids.length })),
    createAutoTagJob: vi.fn(async ({ postIds }) => ({ id: 1, status: 'completed', total: postIds.length })),
  }
  return { api, default: api }
})

import HomeView from './HomeView.vue'
import { useAuthStore } from '../account'
import { usePostsStore } from '../posts'

const POSTS = [1, 2, 3].map((id) => ({
  id,
  extension: '.png',
  width: 100,
  height: 100,
  fileSize: 2048,
  safety: 'safe',
  tags: ['cat'],
  thumbUrl: `/thumb/${id}.webp`,
}))

let router

async function mountHome({ sharedWithMe = [], serverLibrary } = {}) {
  router = createRouter({
    history: createMemoryHistory(),
    routes: [
      { path: '/', component: HomeView },
      { path: '/post/:id', component: { template: '<div />' } },
    ],
  })
  router.push('/')
  await router.isReady()
  const pinia = createPinia()
  useAuthStore(pinia).user = { id: 1, username: 'neko', sharedWithMe, serverLibrary }
  const wrapper = mount(HomeView, { global: { plugins: [pinia, router] } })
  await flushPromises()
  return wrapper
}

describe('HomeView library search', () => {
  const answer = (results) => ({ ok: true, json: async () => ({ results, total: results.length, pages: 1 }) })
  const failure = { ok: false, status: 500, json: async () => ({ detail: 'database is locked' }) }
  let waiting

  async function search(wrapper, order) {
    await wrapper.findAll('.sort-controls select').at(-1).setValue(order)
    await flushPromises()
  }

  beforeEach(() => {
    localStorage.clear()
    waiting = []
    globalThis.fetch = vi.fn(() => new Promise((resolve) => { waiting.push(resolve) }))
    vi.spyOn(console, 'error').mockImplementation(() => {})
  })

  afterEach(() => {
    vi.restoreAllMocks()
  })

  it('shows the posts of a library as soon as it is accepted', async () => {
    const wrapper = await mountHome()
    waiting.shift()(answer(POSTS.slice(0, 1)))
    await flushPromises()
    useAuthStore().user = { ...useAuthStore().user, sharedWithMe: ['alice'] }
    await flushPromises()
    waiting.shift()(answer(POSTS))
    await flushPromises()
    expect(wrapper.findAll('.post-card')).toHaveLength(3)
  })

  it('says when a search failed instead of showing the earlier posts, and tries again', async () => {
    const wrapper = await mountHome()
    waiting[0](answer(POSTS))
    await flushPromises()
    expect(wrapper.findAll('.post-card')).toHaveLength(3)

    await search(wrapper, 'asc')
    waiting[1](failure)
    await flushPromises()
    expect(wrapper.get('[role="alert"]').text()).toContain('The server could not finish the search (error 500).')
    expect(wrapper.findAll('.post-card')).toHaveLength(0)
    expect(wrapper.text()).not.toContain('posts found')

    await wrapper.findAll('[role="alert"] button').find((b) => b.text() === 'Try again').trigger('click')
    expect(wrapper.find('[role="alert"]').exists()).toBe(false)
    expect(wrapper.text()).toContain('Fetching posts...')
    expect(fetch.mock.calls[2][0]).toBe(fetch.mock.calls[1][0])
    waiting[2](answer([]))
    await flushPromises()
    expect(wrapper.text()).toContain('No posts found')
    expect(wrapper.find('[role="alert"]').exists()).toBe(false)
  })

  it('names the owner on the posts others share, also for a screen reader', async () => {
    const wrapper = await mountHome()
    waiting[0](answer([
      POSTS[0],
      { ...POSTS[1], sharedBy: 'alice', canEdit: false },
      { ...POSTS[2], sharedBy: 'gallery', canEdit: false, inServerLibrary: true, addedBy: 'kim' },
    ]))
    await flushPromises()
    const [mine, shared, everyones] = wrapper.findAll('.post-card')
    expect(shared.get('[aria-label="Shared by alice"]').text()).toBe('alice')
    expect(everyones.get('[aria-label="Server library, added by kim"]').text()).toBe('Server library')
    expect(mine.find('[aria-label^="Shared by"]').exists()).toBe(false)
  })

  it('searches one library when asked to, offered only to those somebody shares with', async () => {
    expect((await mountHome()).find('.library-choice').exists()).toBe(false)
    const wrapper = await mountHome({ sharedWithMe: ['alice', 'gallery'], serverLibrary: { name: 'gallery', mayAdd: false, mustAdd: false } })
    const asked = () => new URL(fetch.mock.lastCall[0], 'http://neko').searchParams.get('library')
    expect(asked()).toBeNull()
    const choice = wrapper.get('.library-choice')
    expect(choice.findAll('option').map((option) => option.text())).toEqual(['All libraries', 'My library', 'Server library', "alice's library"])
    for (const library of ['mine', 'user:gallery', 'user:alice']) {
      await choice.setValue(library)
      await flushPromises()
      expect(asked()).toBe(library)
      expect(router.currentRoute.value.query).toEqual({ library })
    }
    await choice.setValue('')
    await flushPromises()
    expect(asked()).toBeNull()
  })

  it('lets a post page step on into the next page of exactly this search', async () => {
    const wrapper = await mountHome()
    await search(wrapper, 'asc')
    waiting[1]({ ok: true, json: async () => ({ results: POSTS, total: 45, pages: 2 }) })
    await flushPromises()
    const goingOn = usePostsStore().loadAhead(3, 1)
    expect(fetch.mock.calls[2][0]).toBe(fetch.mock.calls[1][0].replace('page=1', 'page=2'))
    waiting[2]({ ok: true, json: async () => ({ results: [{ id: 4 }], total: 45, pages: 2 }) })
    await goingOn
    expect(usePostsStore().gridNeighbors(3)).toEqual({ prev: 2, next: 4 })
    // The grid keeps its own page.
    expect(wrapper.findAll('.post-card')).toHaveLength(3)
  })

  it('starts at page 1 again when a rating is unticked, in the address too', async () => {
    const wrapper = await mountHome()
    const answered = async () => {
      waiting.at(-1)({ ok: true, json: async () => ({ results: POSTS, total: 100, pages: 3 }) })
      await flushPromises()
    }
    await answered()
    const next = () => wrapper.findAll('.pagination button').at(-1).trigger('click')
    await next()
    await flushPromises()
    await answered()
    await wrapper.get('.safety-checkbox.unsafe input').setValue(false)
    await flushPromises()
    await answered()
    expect(fetch.mock.lastCall[0]).toContain('page=1&')
    expect(fetch.mock.lastCall[0]).toContain('hide=unsafe')
    expect(router.currentRoute.value.query.page).toBeUndefined()
    await next()
    await flushPromises()
    expect(fetch.mock.lastCall[0]).toContain('page=2&')
  })

  it('keeps the newer search when the one before it fails late', async () => {
    const wrapper = await mountHome()
    await search(wrapper, 'asc')
    waiting[1](answer(POSTS))
    waiting[0](failure)
    await flushPromises()
    expect(wrapper.findAll('.post-card')).toHaveLength(3)
    expect(wrapper.find('[role="alert"]').exists()).toBe(false)
  })
})

describe('HomeView batch panel', () => {
  beforeEach(() => {
    localStorage.clear()
    globalThis.fetch = vi.fn(async () => ({
      ok: true,
      json: async () => ({ results: POSTS, total: POSTS.length, pages: 1 }),
    }))
  })

  afterEach(() => {
    vi.restoreAllMocks()
  })

  it('opens from Select, selects the page, docks right, and clears on Done', async () => {
    const wrapper = await mountHome()
    expect(wrapper.text()).toContain('3 posts found')
    expect(wrapper.find('.batch-panel').exists()).toBe(false)

    await wrapper.get('.select-toggle').trigger('click')
    await vi.dynamicImportSettled()
    const panel = wrapper.get('.batch-panel')
    expect(panel.classes()).toContain('dock-bottom')
    expect(wrapper.findAll('.batch-card')).toHaveLength(5)

    const headerButton = (label) => panel.findAll('.batch-header button').find((b) => b.text() === label)
    await headerButton('Select page').trigger('click')
    expect(panel.get('.batch-count').text()).toBe('3')
    expect(wrapper.findAll('.post-card.selected')).toHaveLength(3)

    await panel.get('button[aria-label="Dock on the right"]').trigger('click')
    expect(wrapper.get('.batch-panel').classes()).toContain('dock-right')
    expect(localStorage.getItem('nekobooru.batchPanelDock')).toBe('right')

    await headerButton('Done').trigger('click')
    expect(wrapper.find('.batch-panel').exists()).toBe(false)
    await wrapper.get('.select-toggle').trigger('click')
    await vi.dynamicImportSettled()
    expect(wrapper.get('.batch-count').text()).toBe('0')
  })

  it('leaves out the selected posts somebody else shares, and says how many', async () => {
    const confirm = vi.spyOn(window, 'confirm').mockReturnValue(true)
    const { api } = await import('../api')
    api.bulkDeletePosts.mockClear()
    const theirs = { ...POSTS[2], sharedBy: 'alice', canEdit: false }
    fetch.mockImplementation(async () => ({ ok: true, json: async () => ({ results: [POSTS[0], POSTS[1], theirs], total: 3, pages: 1 }) }))
    const wrapper = await mountHome({ sharedWithMe: ['alice'] })
    await wrapper.get('.select-toggle').trigger('click')
    await vi.dynamicImportSettled()
    const press = async (label) => {
      await wrapper.findAll('.batch-panel button').find((b) => b.text() === label).trigger('click')
      await flushPromises()
    }

    await wrapper.findAll('.post-card')[2].trigger('click')
    expect(wrapper.get('.batch-left-out').text()).toContain('1 selected post is shared with you and will be left out.')
    expect(wrapper.findAll('.batch-panel button').find((b) => b.text() === 'Delete').attributes('disabled')).toBeDefined()

    await press('Select page')
    expect(wrapper.get('.batch-count').text()).toBe('3')
    expect(wrapper.get('.batch-left-out').text()).toContain('change only the other 2')
    await press('Run & Apply')
    expect(api.createAutoTagJob.mock.lastCall[0].postIds).toEqual([1, 2])
    await press('Delete')
    expect(confirm.mock.lastCall[0]).toContain('Delete 2 selected post(s)?')
    expect(api.bulkDeletePosts).toHaveBeenCalledWith([1, 2])
    expect(wrapper.get('.batch-status').text()).toContain('Deleted 2 selected post(s). 1 shared post is left as it is.')
  })

  it('moves your own posts to the server library, and says what stayed and why', async () => {
    const confirm = vi.spyOn(window, 'confirm').mockReturnValue(true)
    const { api } = await import('../api')
    api.movePostsToServerLibrary = vi.fn(async () => ({ moved: 2, skipped: [{ postId: 2, reason: 'already_there' }] }))
    const wrapper = await mountHome({ serverLibrary: { name: 'gallery', mayAdd: true, mustAdd: false } })
    await wrapper.get('.select-toggle').trigger('click')
    await vi.dynamicImportSettled()
    for (const card of wrapper.findAll('.post-card')) await card.trigger('click')
    await wrapper.findAll('.batch-panel button').find((b) => b.text() === 'Move to server library').trigger('click')
    await flushPromises()
    expect(confirm.mock.lastCall[0]).toContain('Everyone on this server will see them')
    expect(api.movePostsToServerLibrary).toHaveBeenCalledWith([1, 2, 3])
    expect(wrapper.get('.batch-status').text()).toContain('2 posts moved to the server library. 1 post not moved: already there.')
    expect(wrapper.findAll('.post-card').map((card) => card.text().includes('Server library'))).toEqual([true, false, true])
  })

  it('deletes the selection from the header after confirming', async () => {
    vi.spyOn(window, 'confirm').mockReturnValue(true)
    const { api } = await import('../api')
    const wrapper = await mountHome()
    await wrapper.get('.select-toggle').trigger('click')
    await vi.dynamicImportSettled()
    const deleteButton = () => wrapper.findAll('.batch-header button').find((b) => b.text() === 'Delete')
    expect(deleteButton().attributes('disabled')).toBeDefined()

    await wrapper.findAll('.post-card')[1].trigger('click')
    expect(deleteButton().attributes('disabled')).toBeUndefined()
    await deleteButton().trigger('click')
    await flushPromises()
    expect(api.bulkDeletePosts).toHaveBeenCalledWith([2])
    expect(wrapper.get('.batch-status').text()).toContain('Deleted 1 selected post(s).')
  })
})
