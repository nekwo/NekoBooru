// @vitest-environment jsdom
import AI_MODEL_REGISTRY from '../ai/aiModelRegistry.fixture.json'
import { flushPromises, mount } from '@vue/test-utils'
import { createPinia } from 'pinia'
import { RouterView, createMemoryHistory, createRouter } from 'vue-router'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

const READY_JOB = vi.hoisted(() => ({ id: 'job', revision: 1, artifacts: [{ id: 'art', role: 'source' }] }))

vi.mock('../api', () => {
  const api = {
    getAutoTagSettings: vi.fn(async () => ({ semanticModelId: 'qwen' })),
    getAutoTagStatus: vi.fn(async () => ({ enabled: true })),
    getAiModelDefaults: vi.fn(async () => ({ modelDefaults: { pixaiEnabled: true } })),
    getAutoTagRegistry: vi.fn(async () => AI_MODEL_REGISTRY),
    createUploadJob: vi.fn(async () => READY_JOB),
    uploadJobContent: vi.fn(async () => READY_JOB),
    publishUploadJob: vi.fn(async () => READY_JOB),
    getUploadJob: vi.fn(async () => ({ ...READY_JOB, status: 'completed', resultPostId: 9 })),
    autocomplete: vi.fn(async () => []),
  }
  return { api, default: api }
})

import { api } from '../api'
import { useAuthStore } from '../account/auth.js'
import UploadView from './UploadView.vue'

async function mountUpload(user = null) {
  const router = createRouter({
    history: createMemoryHistory(),
    routes: [
      { path: '/upload', component: UploadView },
      { path: '/post/:id', component: { template: '<div />' } },
    ],
  })
  router.push('/upload')
  await router.isReady()
  const pinia = createPinia()
  useAuthStore(pinia).user = user
  const wrapper = mount(RouterView, { global: { plugins: [pinia, router] } })
  await flushPromises()
  return wrapper
}

async function selectFile(wrapper) {
  const input = wrapper.get('input[type="file"]')
  const file = new File(['abc'], 'cat.png', { type: 'image/png' })
  Object.defineProperty(input.element, 'files', { value: [file], configurable: true })
  await input.trigger('change')
}

async function uploadOne(wrapper) {
  await selectFile(wrapper)
  await wrapper.findAll('.queue-actions button')[1].trigger('click')
  await flushPromises()
  return api.publishUploadJob.mock.lastCall[1]
}

describe('UploadView', () => {
  beforeEach(() => {
    localStorage.clear()
  })

  afterEach(() => {
    vi.restoreAllMocks()
  })

  it('renders the drop zone, paste row and AI upload option', async () => {
    const wrapper = await mountUpload()
    expect(wrapper.get('h1').text()).toBe('Upload')
    expect(wrapper.get('.drop-zone').text()).toContain('Drop files here')
    expect(wrapper.get('.paste-btn').text()).toContain('Paste link or image')
    expect(wrapper.get('.upload-options').text()).toContain('Auto-tag new uploads')
    expect(wrapper.find('.upload-queue').exists()).toBe(false)
  })

  it('queues selected files with AI profiles and removes them again', async () => {
    const wrapper = await mountUpload()
    await selectFile(wrapper)

    const queue = wrapper.get('.upload-queue')
    expect(queue.get('h2').text()).toBe('Queue (1 pending)')
    expect(queue.get('.filename').text()).toBe('cat.png')
    expect(queue.findAll('.ai-profile-btn').map((b) => b.text())).toEqual(['Anime / Booru', 'Realistic', 'Custom'])
    expect(queue.findAll('.queue-actions button').map((b) => b.text())).toEqual(['Clear All', 'Upload All (1)'])

    await queue.findAll('.upload-status button').find((b) => b.text() === 'Remove').trigger('click')
    expect(wrapper.find('.upload-queue').exists()).toBe(false)
  })

  it('asks before the page is left with uploads that are no posts yet', async () => {
    const wrapper = await mountUpload({ username: 'neko' })
    const { $router } = wrapper.vm
    const confirm = vi.spyOn(window, 'confirm').mockReturnValue(false)
    await selectFile(wrapper)
    await $router.push('/post/3')
    expect($router.currentRoute.value.path).toBe('/upload')
    expect(confirm).toHaveBeenCalledWith('One upload is not saved as a post yet. Leave and lose it?')

    await uploadOne(wrapper)
    await $router.push('/post/3')
    expect($router.currentRoute.value.path).toBe('/post/3')
    expect(confirm).toHaveBeenCalledOnce()
  })

  it('lets who may add to the server library choose, and remembers it', async () => {
    const may = { username: 'neko', serverLibrary: { name: 'everyone', mayAdd: true, mustAdd: false } }
    const wrapper = await mountUpload(may)
    const choice = wrapper.get('[data-test="upload-library"]')
    expect(choice.element.selectedOptions[0].text).toBe('My library')
    expect((await uploadOne(wrapper)).library).toBe('mine')
    await choice.setValue('server')
    expect(wrapper.text()).toContain('Everyone on this server will see this.')
    expect((await uploadOne(wrapper)).library).toBe('server')

    expect((await mountUpload(may)).get('[data-test="upload-library"]').element.value).toBe('server')
    // Neither the choice nor what was remembered reaches an account that may not.
    const other = await mountUpload({ username: 'kim', serverLibrary: { name: 'everyone', mayAdd: false, mustAdd: false } })
    expect(other.find('[data-test="upload-library"]').exists()).toBe(false)
    expect((await uploadOne(other)).library).toBe('mine')
  })

  it('says that everyone sees what an account that must share adds, and why an upload was refused', async () => {
    const wrapper = await mountUpload({ username: 'neko', serverLibrary: { name: 'everyone', mayAdd: true, mustAdd: true } })
    expect(wrapper.find('[data-test="upload-library"]').exists()).toBe(false)
    expect(wrapper.text()).toContain('Everyone on this server will see this.')
    api.getUploadJob.mockResolvedValueOnce({ ...READY_JOB, status: 'failed', error: { code: 'file_blocked', message: 'blocked_sha' } })
    expect((await uploadOne(wrapper)).library).toBe('server')
    expect(wrapper.get('.status.error').text()).toContain('An admin has blocked this file on this server.')
    expect(wrapper.get('.progress-banner').text()).toBe('1 of 1 could not be uploaded. The list below says why.')
  })

  it('sends nothing more when sharing becomes a must, until you have seen where it goes', async () => {
    const me = { username: 'neko', serverLibrary: { name: 'everyone', mayAdd: false, mustAdd: false } }
    const wrapper = await mountUpload(me)
    await selectFile(wrapper)
    api.getMe = vi.fn(async () => ({ ...me, serverLibrary: { ...me.serverLibrary, mustAdd: true } }))
    api.publishUploadJob.mockImplementationOnce(async () => {
      window.dispatchEvent(new CustomEvent('neko:rights-changed')) // As the refused request does.
      throw Object.assign(new Error('Everyone shares here.'), { detail: { code: 'must_share' } })
    })
    api.publishUploadJob.mockClear()
    expect((await uploadOne(wrapper)).library).toBe('mine')
    expect(api.publishUploadJob).toHaveBeenCalledTimes(1)
    expect(wrapper.text()).toContain('Everyone shares here.')
    expect(wrapper.text()).toContain('Everyone on this server will see this.')
    expect(wrapper.get('.upload-queue h2').text()).toBe('Queue (2 pending)')
  })

  it('shows what a link brought when it works at the second try', async () => {
    const failed = { ...READY_JOB, artifacts: [], status: 'failed', message: 'HTTP 503', canRetry: true }
    const brought = ['one', 'two'].map((id) => (
      { id, role: 'source', filename: `${id}.png`, fileSize: 5, mimeType: 'image/png', contentUrl: `/${id}` }))
    api.createUploadJob.mockResolvedValueOnce({ ...READY_JOB, artifacts: [], status: 'created' })
    api.getUploadJob.mockResolvedValueOnce(failed)
      .mockResolvedValueOnce({ ...READY_JOB, status: 'content_ready', artifacts: brought, source: { tags: ['cat'] } })
    api.retryUploadJob = vi.fn(async () => ({ ...failed, status: 'created', canRetry: false }))
    const wrapper = await mountUpload({ isAdmin: true, may: {} })
    vi.stubGlobal('navigator', { clipboard: { readText: async () => 'https://social.test/@neko/123' } })
    await wrapper.get('.paste-btn').trigger('click')
    await flushPromises()
    vi.unstubAllGlobals()
    expect(wrapper.get('.upload-item .status.error').text()).toContain('HTTP 503')

    await wrapper.findAll('.job-actions button').find((button) => button.text() === 'Retry').trigger('click')
    await flushPromises()
    expect(wrapper.findAll('.upload-item .filename').map((name) => name.text())).toEqual(['one.png', 'two.png'])
    expect(wrapper.find('.status.error').exists()).toBe(false)
    await wrapper.findAll('.queue-actions button')[1].trigger('click')
    await flushPromises()
    expect(api.publishUploadJob.mock.lastCall[1]).toMatchObject({ artifactId: 'two', tags: ['cat'] })
  })

  it('offers neither links nor AI to an account that may not use them', async () => {
    const wrapper = await mountUpload({ username: 'neko', may: { downloadLinks: false, useAi: false } })
    expect(wrapper.text()).toContain('Adding from links is not switched on for your account.')
    expect(wrapper.find('.clip-editor').exists()).toBe(false)
    expect(wrapper.text()).not.toMatch(/auto-tag/i)
    await selectFile(wrapper)
    expect(wrapper.find('.ai-profile-btn').exists()).toBe(false)
  })
})
