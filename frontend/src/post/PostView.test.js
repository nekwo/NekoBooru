// @vitest-environment jsdom
import AI_MODEL_REGISTRY from '../ai/aiModelRegistry.fixture.json'
import { flushPromises, mount } from '@vue/test-utils'
import { createPinia } from 'pinia'
import { createMemoryHistory, createRouter } from 'vue-router'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

const POST = {
  id: 7,
  filename: 'cat.png',
  extension: '.png',
  width: 640,
  height: 480,
  fileSize: 2048,
  safety: 'safe',
  tags: ['cat'],
  tagDetails: [{ name: 'cat', category: 'general', usageCount: 4 }],
  contentUrl: '/content/7.png',
  createdAt: '2026-01-02T03:04:05Z',
  isFavorited: false,
}

vi.mock('../api', () => {
  const api = {
    getPost: vi.fn(async () => structuredClone(POST)),
    getPostNeighbors: vi.fn(async () => ({ prev: null, next: 8 })),
    getPools: vi.fn(async () => ({ results: [{ id: 1, name: 'Favourites' }] })),
    getAutoTagSettings: vi.fn(async () => ({ semanticModelId: 'qwen' })),
    getAutoTagStatus: vi.fn(async () => ({ enabled: true, models: [] })),
    getAiModelDefaults: vi.fn(async () => ({ modelDefaults: {} })),
    getAutoTagRegistry: vi.fn(async () => AI_MODEL_REGISTRY),
    getPostAiAnalysis: vi.fn(async () => ({
      results: [{ id: 3, modelName: 'Qwen', profile: 'anime', description: 'A cat on a sofa.', semanticTags: ['cozy'] }],
    })),
    getComments: vi.fn(async () => []),
    autocomplete: vi.fn(async () => [{ name: 'new_tag', usageCount: 3, categoryColor: '#fff' }]),
    autocompleteWithBoorus: vi.fn(async () => ({ tags: [], unanswered: [] })),
    updatePost: vi.fn(async () => ({})),
    createOptimizeJob: vi.fn(async (request) => ({ id: request.preview ? 'preview' : 'apply', status: 'queued' })),
    getOptimizeJob: vi.fn(async (id) => ({
      id,
      status: 'completed',
      optimized: 1,
      results: [id === 'preview'
        ? { postId: 7, status: 'preview', previewId: 'p1', previewUrl: '/preview/p1.png', extension: '.png', oldSize: 2048, newSize: 1024 }
        : { postId: 7, status: 'optimized', oldSize: 2048, newSize: 1024 }],
    })),
  }
  return { api, default: api }
})

import PostView from './PostView.vue'
import { useAuthStore } from '../account/auth.js'
import { usePostsStore } from '../posts/posts.js'

let mounted = null

async function mountPost({ gridPosts = [], gridSearch } = {}) {
  const router = createRouter({
    history: createMemoryHistory(),
    routes: [
      { path: '/', component: { template: '<div />' } },
      { path: '/post/:id', name: 'post', component: PostView },
      { path: '/settings', component: { template: '<div />' } },
      { path: '/tags', component: { template: '<div />' } },
    ],
  })
  router.push('/post/7')
  await router.isReady()
  const pinia = createPinia()
  usePostsStore(pinia).rememberGrid(gridPosts, gridSearch)
  usePostsStore(pinia).setBrowseContext(gridSearch?.search || {})
  const wrapper = mount(PostView, { global: { plugins: [pinia, router] }, attachTo: document.body })
  mounted = wrapper
  await flushPromises()
  return wrapper
}

describe('PostView', () => {
  beforeEach(() => {
    localStorage.clear()
  })

  afterEach(() => {
    mounted?.unmount() // Or it would answer the next test's arrow keys.
    vi.restoreAllMocks()
    document.body.innerHTML = ''
  })

  it('renders the media, info, semantic description, tags, actions and tools', async () => {
    const { api } = await import('../api')
    const wrapper = await mountPost({ gridSearch: { search: { query: 'cat', hide: 'unsafe' } } })
    expect(api.getPostNeighbors).toHaveBeenLastCalledWith('7', { q: 'cat', sort: 'date', order: 'desc', hide: 'unsafe' })
    expect(wrapper.find('.media-container').exists()).toBe(true)
    expect(wrapper.find('.nav-next').exists()).toBe(true)
    expect(wrapper.find('.nav-prev').exists()).toBe(false)
    expect(wrapper.get('.post-info-id').text()).toContain('#7')
    expect(wrapper.get('.post-info-meta').text()).toContain('640 × 480')
    expect(wrapper.get('.post-info-meta').text()).toContain('2.0 KB')
    expect(wrapper.get('.semantic-description-card').text()).toContain('A cat on a sofa.')
    expect(wrapper.findAll('.sidebar-section h3').map((h) => h.text())).toEqual(['Semantic Description', 'Tags'])
    expect(wrapper.get('.actions').text()).toContain('Add to Pool')
    expect(wrapper.findAll('.post-tools-tab').map((b) => b.text())).toEqual(['AI Tags', 'Similar', 'Search', 'Optimize'])
    expect(wrapper.get('.post-tools-tab.active').text()).toBe('Similar')

    await wrapper.findAll('.post-tools-tab').find((b) => b.text() === 'Optimize').trigger('click')
    expect(wrapper.get('.post-tools-tab.active').text()).toBe('Optimize')
    expect(wrapper.get('.post-optimize-summary').text()).toContain('Media Optimizer')
    expect(wrapper.get('.ai-profile-actions').text()).toContain('Anime / Booru')
  })

  it('says that the AI has yet to tag the post, then shows its tags', async () => {
    const { api } = await import('../api')
    api.getTagging = vi.fn(async () => ({ posts: { 7: { state: 'running', message: null } } }))
    const wrapper = await mountPost()
    expect(api.getTagging).toHaveBeenCalledWith([7])
    expect(wrapper.get('.tagging-note').text()).toContain('The AI is looking at this post.')

    api.getTagging.mockResolvedValue({ posts: { 7: { state: 'done', message: null } } })
    api.getPost.mockResolvedValueOnce({ ...POST, tags: ['cat', 'cushion'], tagDetails: [...POST.tagDetails, { name: 'cushion', category: 'general', usageCount: 1 }] })
    await vi.waitFor(() => expect(wrapper.text()).toContain('cushion'), { timeout: 5000 })
    expect(wrapper.find('.tagging-note').exists()).toBe(false)
    delete api.getTagging
  })

  it('offers only what works on a post another account shares', async () => {
    const { api } = await import('../api')
    api.getPostNeighbors.mockImplementationOnce(async () => ({ prev: null, next: null }))
    api.getPost.mockImplementationOnce(async () => ({ ...POST, sharedBy: 'alice', canEdit: false }))
    // The server's times are UTC, although they do not say so.
    api.getComments.mockImplementationOnce(async () => [{ id: 1, text: 'What a cat', author: 'bob', createdAt: '2026-01-02T03:04:05.123456' }])
    const wrapper = await mountPost()
    expect(wrapper.get('.post-info').text()).toContain('Shared by alice. You can look at it, but not change it.')
    expect(wrapper.text()).toContain('A cat on a sofa.')
    expect(wrapper.text()).toContain('What a cat')
    expect(wrapper.get('.comment-meta').text()).toContain(`bob · ${new Date('2026-01-02T03:04:05Z').toLocaleString()}`)
    expect(wrapper.findAll('.safety-btn').every((rating) => rating.element.disabled)).toBe(true)
    const buttons = wrapper.findAll('.post-sidebar button:not(.safety-btn):not(.tag-name)').map((button) => button.text()).filter(Boolean)
    expect(buttons.slice(0, 4)).toEqual(['🐾 Favorite', 'Report', 'Similar', 'Search'])
    for (const refused of ['Edit', 'Edit Tags', 'Add to Pool', 'Delete', 'AI Tags', 'Optimize', 'Post Comment']) {
      expect(buttons).not.toContain(refused)
    }
  })

  it('asks for a new link once the one to the image CDN has run out', async () => {
    const { api } = await import('../api')
    api.getPostNeighbors.mockImplementationOnce(async () => ({ prev: null, next: null }))
    api.getPost.mockImplementationOnce(async () => ({ ...POST, contentUrl: 'https://pics.example/old/7.png' }))
    const wrapper = await mountPost()
    api.getPost.mockImplementationOnce(async () => ({ ...POST, contentUrl: 'https://pics.example/new/7.png' }))
    await wrapper.get('.media-wrapper img').trigger('error')
    await flushPromises()
    expect(wrapper.get('.media-wrapper img').attributes('src')).toBe('https://pics.example/new/7.png')
  })

  it('reports a post somebody shares, with a reason, and says when that failed', async () => {
    const { api } = await import('../api')
    api.getPostNeighbors.mockImplementationOnce(async () => ({ prev: null, next: null }))
    api.getPost.mockImplementationOnce(async () => ({ ...POST, sharedBy: 'alice', canEdit: false }))
    api.reportPost = vi.fn().mockRejectedValueOnce(new Error('You have reported this post already.')).mockResolvedValue({})
    const wrapper = await mountPost()
    await wrapper.findAll('.actions button').find((b) => b.text() === 'Report').trigger('click')
    expect(wrapper.get('.modal button[type="submit"]').attributes('disabled')).toBeDefined()
    await wrapper.get('#report-reason').setValue(' That is my face. ')
    await wrapper.get('form.modal').trigger('submit')
    await flushPromises()
    expect(wrapper.get('.modal [role="alert"]').text()).toBe('You have reported this post already.')
    await wrapper.get('form.modal').trigger('submit')
    await flushPromises()
    expect(api.reportPost).toHaveBeenLastCalledWith(7, 'That is my face.')
    expect(wrapper.find('.modal').exists()).toBe(false)
    expect(wrapper.get('.actions').text()).toContain('Reported. An admin will look at it.')
  })

  it('says that a post is in the server library, who added it, and that it is yours to change', async () => {
    const { api } = await import('../api')
    api.getPostNeighbors.mockImplementationOnce(async () => ({ prev: null, next: null }))
    api.getPost.mockImplementationOnce(async () => ({ ...POST, sharedBy: 'gallery', canEdit: true, inServerLibrary: true, addedBy: 'kim' }))
    const wrapper = await mountPost()
    expect(wrapper.get('.post-info-owner').text()).toBe('Server library, added by kim')
    expect(wrapper.find('.edit-tags-btn').exists()).toBe(true)
  })

  it('moves your own post to the server library, for who may add to it', async () => {
    const { api } = await import('../api')
    const wrapper = await mountPost()
    const move = () => wrapper.findAll('.actions button').find((b) => b.text() === 'Move to server library')
    expect(move()).toBeUndefined()
    useAuthStore().user = { id: 1, username: 'neko', serverLibrary: { name: 'gallery', mayAdd: true, mustAdd: false } }
    await flushPromises()
    vi.spyOn(window, 'confirm').mockReturnValue(true)
    api.movePostsToServerLibrary = vi.fn(async () => ({ moved: 1, skipped: [] }))
    api.getPost.mockImplementationOnce(async () => ({ ...POST, sharedBy: 'gallery', canEdit: true, inServerLibrary: true, addedBy: 'neko' }))
    await move().trigger('click')
    await flushPromises()
    expect(api.movePostsToServerLibrary).toHaveBeenCalledWith([7])
    expect(wrapper.get('.post-info-owner').text()).toBe('Server library, added by you')
    expect(wrapper.get('.actions [role="status"]').text()).toBe('1 post moved to the server library.')
    expect(move()).toBeUndefined()
  })

  it('offers no AI tagging to an account that may not use it', async () => {
    const wrapper = await mountPost()
    useAuthStore().user = { id: 1, username: 'neko', may: { useAi: false } }
    await flushPromises()
    expect(wrapper.findAll('.post-tools-tab').map((b) => b.text())).toEqual(['Similar', 'Search', 'Optimize'])
  })

  it('opens with what the grid shows, and never puts a late answer on a later post', async () => {
    const { api } = await import('../api')
    const answers = {}
    for (let i = 0; i < 2; i += 1) {
      api.getPost.mockImplementationOnce((id) => new Promise((resolve) => { answers[id] = resolve }))
      api.getPostNeighbors.mockImplementationOnce(() => new Promise(() => {}))
      api.getComments.mockImplementationOnce(async (id) => [{ id, text: `about ${id}`, createdAt: POST.createdAt }])
    }
    const onGrid = (id) => ({ ...POST, id, contentUrl: `/content/${id}.png`, thumbUrl: `/thumb/${id}.jpg` })
    const wrapper = await mountPost({ gridPosts: [onGrid(7), onGrid(8)] })
    expect(wrapper.get('.post-info-id').text()).toContain('#7')
    expect(wrapper.get('.media-wrapper img').attributes('style')).toContain('/thumb/7.jpg')
    const earlierPicture = wrapper.get('.media-wrapper img').element

    window.dispatchEvent(new KeyboardEvent('keydown', { key: 'ArrowRight' }))
    await flushPromises()
    expect(wrapper.get('.post-info-id').text()).toContain('#8')
    await vi.waitFor(() => expect(wrapper.text()).toContain('about 8'))
    earlierPicture.dispatchEvent(new Event('load'))
    await flushPromises()
    expect(wrapper.get('.media-wrapper img').attributes('style')).toContain('/thumb/8.jpg')
    answers[8]({ ...onGrid(8), width: 1111 })
    answers[7](onGrid(7))
    await flushPromises()
    expect(wrapper.get('.post-info-id').text()).toContain('#8')
    expect(wrapper.get('.post-info-meta').text()).toContain('1111')
  })

  describe('while an arrow key is held', () => {
    const onGrid = (id) => ({ ...POST, id, contentUrl: `/content/${id}.png`, thumbUrl: `/thumb/${id}.jpg` })
    const next = async (key = 'ArrowRight') => {
      window.dispatchEvent(new KeyboardEvent('keydown', { key }))
      await flushPromises()
      vi.advanceTimersByTime(30)
    }
    const rest = async () => {
      vi.advanceTimersByTime(1000)
      await flushPromises()
    }
    const askedAbout = (call) => call.mock.calls.map(([id]) => Number(id))
    let api

    beforeEach(async () => {
      vi.useFakeTimers({ toFake: ['setTimeout', 'clearTimeout', 'performance'] })
      ;({ api } = await import('../api'))
      for (const call of [api.getPost, api.getPostNeighbors, api.getPostAiAnalysis, api.getComments]) call.mockClear()
      api.getPost.mockImplementation(async (id) => onGrid(Number(id)))
      api.getPostNeighbors.mockImplementation(async (id) => ({ prev: Number(id) - 1, next: Number(id) + 1 }))
      api.getComments.mockImplementation(async (id) => [{ id, text: `about ${id}`, createdAt: POST.createdAt }])
    })

    afterEach(() => {
      vi.useRealTimers()
      api.getPost.mockImplementation(async () => structuredClone(POST))
      api.getPostNeighbors.mockImplementation(async () => ({ prev: null, next: 8 }))
      api.getComments.mockImplementation(async () => [])
    })

    it('shows every post passed, and asks the server only about the one stopped at', async () => {
      const wrapper = await mountPost({ gridPosts: [6, 7, 8, 9, 10, 11].map(onGrid) })
      expect(wrapper.text()).toContain('about 7')
      for (const id of [8, 9, 10]) {
        await next()
        expect(wrapper.get('.post-info-id').text()).toContain(`#${id}`)
        expect(wrapper.text()).toContain('Loading comments...')
      }
      await rest()
      expect(wrapper.text()).toContain('about 10')
      for (const call of [api.getPost, api.getPostNeighbors, api.getPostAiAnalysis, api.getComments]) {
        expect(askedAbout(call)).toEqual([7, 10])
      }
    })

    describe('past the end of the grid\'s page', () => {
      // Three pages of 20: posts 41 to 60, then 1 to 20 (the grid's), then 21 to 40.
      const page = (number) => Array.from({ length: 20 }, (_, index) => onGrid([41, 1, 21][number - 1] + index))
      const search = { query: 'cat', page: 2, limit: 20, sort: 'id', order: 'asc', library: 'user:alice' }
      const onSecondPage = { gridPosts: page(2), gridSearch: { search, total: 60, pages: 3 } }
      const pagesAsked = () => api.getPosts.mock.calls.map(([params]) => params)
      const asked = (number) => ({ q: 'cat', page: number, limit: 20, sort: 'id', order: 'asc', library: 'user:alice' })

      beforeEach(() => {
        api.getPosts = vi.fn(async (params) => ({ results: page(params.page), total: 60, pages: 3 }))
      })

      it('goes on through the pages around it, asking only about posts rested at', async () => {
        const wrapper = await mountPost(onSecondPage)
        expect(api.getPosts).not.toHaveBeenCalled()
        for (let id = 8; id <= 35; id += 1) {
          await next()
          expect(wrapper.get('.post-info-id').text()).toContain(`#${id}`)
        }
        await rest()
        for (let step = 1; step <= 40; step += 1) {
          await next('ArrowLeft')
          const id = step < 35 ? 35 - step : 95 - step
          expect(wrapper.get('.post-info-id').text()).toContain(`#${id}`)
        }
        await rest()
        expect(pagesAsked()).toEqual([asked(3), asked(1)])
        expect(api.getPostNeighbors).toHaveBeenLastCalledWith('55', { q: 'cat', sort: 'id', order: 'asc', library: 'user:alice' })
        for (const call of [api.getPost, api.getPostNeighbors]) expect(askedAbout(call)).toEqual([7, 35, 34, 55])
      })

      it('asks about every post when the page cannot be loaded or no longer follows', async () => {
        for (const answer of [null, { results: page(3), total: 59, pages: 3 }]) {
          api.getPost.mockClear()
          api.getPosts = vi.fn(async () => answer || Promise.reject(new Error('offline')))
          const wrapper = await mountPost(onSecondPage)
          for (let id = 8; id <= 23; id += 1) await next()
          expect(wrapper.get('.post-info-id').text()).toContain('#23')
          expect(api.getPosts).toHaveBeenCalledTimes(1)
          expect(askedAbout(api.getPost)).toEqual(expect.arrayContaining([21, 22, 23]))
          wrapper.unmount()
        }
      })
    })

    it('keeps an edit made before the server was asked', async () => {
      const wrapper = await mountPost({ gridPosts: [6, 7, 8, 9].map(onGrid) })
      await next()
      let saved
      api.updatePost.mockImplementationOnce(() => new Promise((resolve) => { saved = resolve }))
      await wrapper.get('.safety-btn.unsafe').trigger('click')
      await rest()
      expect(wrapper.get('.safety-btn.unsafe').classes()).toContain('active')
      api.getPost.mockImplementation(async (id) => ({ ...onGrid(Number(id)), safety: 'unsafe' }))
      saved({})
      await rest()
      expect(wrapper.get('.safety-btn.unsafe').classes()).toContain('active')
      expect(askedAbout(api.getPost)).toEqual([7, 8])
    })
  })

  it('keeps an edit made while the server was still answering', async () => {
    const { api } = await import('../api')
    let answer
    api.getPost
      .mockImplementationOnce(() => new Promise((resolve) => { answer = resolve }))
      .mockImplementationOnce(async () => ({ ...POST, isFavorited: true }))
    api.getPostNeighbors.mockImplementationOnce(async () => ({ prev: null, next: null }))
    api.toggleFavorite = vi.fn(async () => ({ isFavorited: true }))
    const wrapper = await mountPost({ gridPosts: [POST] })
    await wrapper.get('.actions button').trigger('click')
    await flushPromises()
    answer({ ...POST, isFavorited: false })
    await flushPromises()
    expect(wrapper.get('.actions button').text()).toContain('Unfavorite')
    expect(usePostsStore().withChanges([POST])[0].isFavorited).toBe(true)
  })

  it('puts a saved comment only on its own post, once, and keeps what was typed since', async () => {
    const { api } = await import('../api')
    const comment = (id, text) => ({ id, text, createdAt: POST.createdAt })
    const saved = []
    const listed = {}
    api.createComment = vi.fn(() => new Promise((resolve) => { saved.push(resolve) }))
    for (let i = 0; i < 2; i += 1) {
      api.getPost.mockImplementationOnce(async (id) => ({ ...POST, id: Number(id) }))
      api.getComments.mockImplementationOnce((id) => new Promise((resolve) => { listed[id] = resolve }))
    }
    const wrapper = await mountPost({ gridPosts: [POST, { ...POST, id: 8 }] })
    const box = wrapper.get('.comment-form textarea')
    const send = async (text) => {
      await box.setValue(text)
      await wrapper.get('.comment-form').trigger('submit')
    }
    const shown = () => wrapper.findAll('.comment-content p').map((text) => text.text())

    await send('about 7')
    window.dispatchEvent(new KeyboardEvent('keydown', { key: 'ArrowRight' }))
    await vi.waitFor(() => expect(listed[8]).toBeDefined())
    await box.setValue('for 8')
    saved[0](comment(1, 'about 7'))
    await flushPromises()
    expect(shown()).toEqual([])
    expect(box.element.value).toBe('for 8')

    // The list was read after the first of these was saved, and before the second.
    await send('one')
    expect(wrapper.get('.comment-form button').attributes('disabled')).toBeDefined()
    await wrapper.get('.comment-form').trigger('submit')
    expect(api.createComment).toHaveBeenCalledTimes(2)
    saved[1](comment(2, 'one'))
    await flushPromises()
    await send('two')
    saved[2](comment(3, 'two'))
    await flushPromises()
    expect(box.element.value).toBe('')
    listed[8]([comment(2, 'one')])
    await flushPromises()
    expect(shown()).toEqual(['one', 'two'])
  })

  it('shows a picture from the CDN, and saves it from this server', async () => {
    const { api } = await import('../api')
    const sha256 = 'ab12'.repeat(16)
    const cdn = 'https://pics.example/x9/sig'
    api.getPostNeighbors.mockImplementationOnce(async () => ({ prev: null, next: null }))
    api.getPost.mockImplementationOnce(async () => ({
      ...POST, extension: '.mp4', sha256, contentUrl: `${cdn}/${sha256}.mp4`, thumbUrl: `${cdn}/${sha256}.jpg`,
    }))
    const fetched = vi.spyOn(globalThis, 'fetch').mockRejectedValue(new TypeError('Failed to fetch'))
    const opened = vi.spyOn(window, 'open').mockReturnValue(null)
    const wrapper = await mountPost()
    await vi.waitFor(() => expect(wrapper.find('[title="Download"]').exists()).toBe(true))
    expect(wrapper.get('.media-container video').attributes('src')).toBe(`${cdn}/${sha256}.mp4`)
    // Asking for CORS would show nothing at all from a CDN that does not answer it.
    expect(wrapper.get('.media-container video').attributes('crossorigin')).toBeUndefined()

    await wrapper.get('[title="Download"]').trigger('click')
    await wrapper.get('[title="Download as GIF"]').trigger('click')
    await flushPromises()
    const own = `/api/media/posts/ab/${sha256}.mp4`
    expect(fetched.mock.calls.map(([url]) => url)).toEqual([own, `${own}?format=gif`])
    expect(opened.mock.calls.map(([url]) => url)).toEqual([own, `${own}?format=gif`])
  })

  it('says why a video was not made into a GIF', async () => {
    const { api } = await import('../api')
    api.getPostNeighbors.mockImplementationOnce(async () => ({ prev: null, next: null }))
    api.getPost.mockImplementationOnce(async () => ({ ...POST, extension: '.mp4', contentUrl: '/media/1.mp4', thumbUrl: '/thumbs/1.jpg' }))
    const detail = { code: 'server_busy', message: 'The server is busy with other downloads.', retryAfter: 15 }
    vi.spyOn(globalThis, 'fetch').mockResolvedValue(new Response(JSON.stringify({ detail }), { status: 503 }))
    const opened = vi.spyOn(window, 'open').mockReturnValue(null)
    const wrapper = await mountPost()
    await vi.waitFor(() => expect(wrapper.find('[title="Download as GIF"]').exists()).toBe(true))
    await wrapper.get('[title="Download as GIF"]').trigger('click')
    await vi.waitFor(() => expect(wrapper.get('.media-viewer [role="alert"]').text()).toBe(detail.message))
    expect(opened).not.toHaveBeenCalled()
  })

  it('says when the comments could not be loaded, and tries again', async () => {
    vi.spyOn(console, 'error').mockImplementation(() => {})
    const { api } = await import('../api')
    api.getComments.mockRejectedValueOnce(new Error('offline'))
    const wrapper = await mountPost()
    const comments = wrapper.get('.comments-list')
    expect(comments.text()).toContain('The comments could not be loaded.')
    expect(comments.text()).not.toContain('No comments yet')
    await comments.get('button').trigger('click')
    await flushPromises()
    expect(comments.text()).toBe('No comments yet')
  })

  it('keeps an unsent comment for its own post, and only until sign-out', async () => {
    const wrapper = await mountPost({ gridPosts: [POST, { ...POST, id: 8 }] })
    const box = () => wrapper.get('.comment-form textarea').element.value
    const step = async (key, id) => {
      window.dispatchEvent(new KeyboardEvent('keydown', { key }))
      await vi.waitFor(() => expect(wrapper.get('.post-info-id').text()).toContain(`#${id}`))
    }
    const { api } = await import('../api')
    api.getPost.mockImplementation(async (id) => ({ ...POST, id: Number(id) }))
    api.getPostNeighbors.mockImplementation(async (id) => (Number(id) === 7 ? { prev: null, next: 8 } : { prev: 7, next: null }))
    const auth = useAuthStore()
    auth.user = { id: 1, username: 'neko' }

    await wrapper.get('.comment-form textarea').setValue('half a thought')
    await step('ArrowRight', 8)
    expect(box()).toBe('')
    await step('ArrowLeft', 7)
    expect(box()).toBe('half a thought')

    auth.clear()
    auth.user = { id: 2, username: 'someone else' }
    await flushPromises()
    expect(box()).toBe('')
    api.getPost.mockImplementation(async () => structuredClone(POST))
    api.getPostNeighbors.mockImplementation(async () => ({ prev: null, next: 8 }))
  })

  // A tag the library lacks is looked up at the boorus, which may take seconds.
  it.each([
    ['Text', '.raw-tag-editor textarea', '.raw-tag-suggestions li', (field) => field.setValue('landsc'), ['landscape']],
    ['Pills', '.tag-input input', '.suggestions li', (field) => field.trigger('keydown', { key: 'Enter' }), []],
  ])('drops a late answer about letters that are gone from Edit Tags (%s)', async (mode, box, rows, goOn, shown) => {
    const { api } = await import('../api')
    let answerLate
    api.autocomplete.mockResolvedValue([])
    api.autocompleteWithBoorus.mockImplementation((word) => {
      if (word === 'land') return new Promise((resolve) => { answerLate = resolve })
      return Promise.resolve({ tags: [{ name: 'landscape', usageCount: 0 }], unanswered: [] })
    })
    const pause = async () => {
      await new Promise((resolve) => setTimeout(resolve, 350))
      await flushPromises()
    }
    try {
      const wrapper = await mountPost()
      await wrapper.get('.edit-tags-btn').trigger('click')
      await wrapper.findAll('.segmented-control button').find((b) => b.text() === mode).trigger('click')
      await wrapper.get(box).setValue('land')
      await pause()
      await goOn(wrapper.get(box))
      await pause()
      answerLate({ tags: [{ name: 'landmine', usageCount: 0 }], unanswered: [] })
      await flushPromises()
      expect(wrapper.findAll(rows).map((row) => row.get('.tag-name').text())).toEqual(shown)
    } finally {
      api.autocomplete.mockImplementation(async () => [{ name: 'new_tag', usageCount: 3, categoryColor: '#fff' }])
      api.autocompleteWithBoorus.mockImplementation(async () => ({ tags: [], unanswered: [] }))
    }
  })

  it('edits tags in the raw editor with autocomplete and saves them', async () => {
    const { api } = await import('../api')
    const wrapper = await mountPost()
    await wrapper.get('.edit-tags-btn').trigger('click')
    expect(wrapper.get('.modal h2').text()).toBe('Edit Tags')
    expect(wrapper.get('.tag-editor-count').text()).toBe('1 tags')

    await wrapper.findAll('.segmented-control button').find((b) => b.text() === 'Text').trigger('click')
    const textarea = wrapper.get('.raw-tag-editor textarea')
    expect(textarea.element.value).toBe('cat')
    await textarea.setValue('cat\nne')
    textarea.element.setSelectionRange(6, 6)
    await new Promise((resolve) => setTimeout(resolve, 200))
    await flushPromises()
    expect(api.autocompleteWithBoorus).toHaveBeenCalledWith('ne', expect.anything())

    await wrapper.get('.raw-tag-suggestions li').trigger('mousedown')
    expect(textarea.element.value).toBe('cat\nnew_tag')

    await wrapper.findAll('.modal-actions button').find((b) => b.text() === 'Save').trigger('click')
    await flushPromises()
    expect(api.updatePost).toHaveBeenCalledWith(7, { addTags: ['new_tag'], removeTags: [], tagCategories: {}, tagDisplayNames: {} })
    expect(wrapper.find('.raw-tag-editor').exists()).toBe(false)
  })

  it.each([
    ['Pills', async (wrapper) => {
      await wrapper.get('.modal .remove-tag').trigger('click')
      await wrapper.get('.modal .tag-input input').setValue('dog')
      await wrapper.get('.modal .tag-input input').trigger('keydown.enter')
    }, ['dog'], ['cat']],
    ['Text', (wrapper) => wrapper.get('.raw-tag-editor textarea').setValue('cat dog'), ['dog'], []],
    ['Clear', (wrapper) => wrapper.get('.clear-tags-btn').trigger('click'), [], ['cat']],
  ])('saves only what was changed in Edit Tags, so other tags added meanwhile stay (%s)', async (way, edit, addTags, removeTags) => {
    const { api } = await import('../api')
    const wrapper = await mountPost()
    await wrapper.get('.edit-tags-btn').trigger('click')
    if (way === 'Text') await wrapper.findAll('.segmented-control button')[1].trigger('click')
    await edit(wrapper)
    await wrapper.findAll('.modal-actions button').find((b) => b.text() === 'Save').trigger('click')
    await flushPromises()
    expect(api.updatePost).toHaveBeenLastCalledWith(7, { addTags, removeTags, tagCategories: {}, tagDisplayNames: {} })
  })

  it('replaces the file with exactly the smaller copy that was previewed', async () => {
    const { api } = await import('../api')
    const wrapper = await mountPost()
    const press = (label, within = '.post-optimize-menu') => wrapper
      .findAll(`${within} button`).find((b) => b.text() === label).trigger('click')

    await wrapper.findAll('.media-optimize-profile').find((b) => b.text().includes('Compact')).trigger('click')
    await press('Preview')
    await vi.waitFor(() => expect(wrapper.get('.optimize-review-card').text()).toContain('50% smaller'), 3000)
    expect(api.createOptimizeJob).toHaveBeenLastCalledWith(expect.objectContaining({
      postIds: [7], preview: true, imageMaxDimension: 640, imageQuality: 82, socialCompatible: false,
    }))

    await press('Set')
    await press('Replace Original', '.optimize-confirm')
    await vi.waitFor(() => expect(wrapper.text()).toContain('Optimized from 2.0 KB to 1.0 KB.'), 3000)
    expect(api.createOptimizeJob).toHaveBeenLastCalledWith(expect.objectContaining({
      postIds: [7], applyMode: 'replace', previewIds: { 7: 'p1' },
    }))
  })
})
