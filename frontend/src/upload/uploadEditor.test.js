// @vitest-environment jsdom
import { flushPromises, mount } from '@vue/test-utils'
import { createPinia, setActivePinia } from 'pinia'
import { beforeEach, describe, expect, it, vi } from 'vitest'

import RemoteClipEditor from './RemoteClipEditor.vue'
import UploadJobProgress from './UploadJobProgress.vue'

vi.mock('../api', () => ({
  default: {
    getUploadJob: vi.fn(),
  },
}))

beforeEach(() => setActivePinia(createPinia()))

describe('RemoteClipEditor', () => {
  beforeEach(() => {
    localStorage.clear()
  })

  it('preserves a late start time while the end field is still being edited', async () => {
    const wrapper = mount(RemoteClipEditor, {
      global: {
        stubs: {
          TagInput: true,
          UploadJobProgress: true,
          RouterLink: true,
        },
      },
    })
    await flushPromises()
    expect(wrapper.findAll('.source-grid input')).toHaveLength(1)
    await wrapper.get('.trim-toggle input').setValue(true)
    await wrapper.get('.range-toggle input').setValue(true)
    const fields = wrapper.findAll('.source-grid input')
    expect(fields).toHaveLength(3)

    await fields[0].setValue('https://www.youtube.com/watch?v=v3V-X_BRp_o')
    await fields[1].setValue('32:35')
    await fields[1].trigger('blur')
    await fields[2].setValue('33:10')
    await fields[2].trigger('blur')

    expect(fields[1].element.value).toBe('32:35.000')
    expect(fields[2].element.value).toBe('33:10.000')
    expect(wrapper.get('.load-btn').attributes('disabled')).toBeUndefined()
  })

  it('loads from the start without a range and accepts Reddit links', async () => {
    const api = (await import('../api')).default
    api.createUploadJob = vi.fn().mockResolvedValue({ id: 'job-1', status: 'probing', sourceUrl: 'https://www.reddit.com/r/videos/s/abc' })
    const wrapper = mount(RemoteClipEditor, {
      global: { stubs: { TagInput: true, UploadJobProgress: true, RouterLink: true } },
    })
    await flushPromises()
    await wrapper.get('.trim-toggle input').setValue(true)
    await wrapper.get('.source-grid input').setValue('https://www.reddit.com/r/videos/s/abc')
    expect(wrapper.text()).toContain('Reddit')
    await wrapper.get('.load-btn').trigger('click')
    await flushPromises()

    expect(api.createUploadJob).toHaveBeenCalledWith(
      expect.objectContaining({ sourceUrl: 'https://www.reddit.com/r/videos/s/abc', selection: { startMs: 0 } }),
      expect.any(String),
    )
  })
})

describe('RemoteClipEditor limits and sign-in', () => {
  beforeEach(() => localStorage.clear())
  const open = async () => {
    const wrapper = mount(RemoteClipEditor, { global: { stubs: { TagInput: true, RouterLink: true } } })
    await flushPromises()
    return wrapper
  }

  it('says why X-ready is not to be had for more than 140 seconds, also when it was chosen before', async () => {
    const wrapper = await open()
    await wrapper.get('.trim-toggle input').setValue(true)
    await wrapper.get('.range-toggle input').setValue(true)
    const [url, start, end] = wrapper.findAll('.source-grid input')
    await url.setValue('https://www.youtube.com/watch?v=x')
    await start.setValue('1:33:02')
    await end.setValue('1:38:45')
    const load = wrapper.get('.load-btn')
    const option = wrapper.get('option[value="x-standard"]')
    expect([load, option].map((each) => each.attributes('disabled'))).toEqual(['', ''])
    for (const each of [load, wrapper.get('.quality-select')]) expect(each.attributes('title')).toContain('at most 140 seconds')
    expect(wrapper.get('.too-long').text()).toContain('choose original quality')

    await wrapper.get('.quality-select select').setValue('original')
    expect(load.attributes('disabled')).toBeUndefined()
    expect(option.attributes('disabled')).toBe('')
    await end.setValue('1:35:22')
    expect(option.attributes('disabled')).toBeUndefined()
  })

  it('offers the browser’s sign-in for a video that wants one, and asks the extension only on the click', async () => {
    const api = (await import('../api')).default
    localStorage.setItem('nekobooru.remoteClipJob', 'job-1')
    const error = { code: 'sign_in_needed', message: 'The site wants you to be signed in.' }
    api.getUploadJob = vi.fn().mockResolvedValue({ id: 'job-1', status: 'failed', message: error.message, sourceUrl: 'https://youtu.be/x', overallProgress: 25, error })
    const asked = []
    let signIn // an older extension does not say it
    const extension = ({ data }) => {
      if (data?.source !== 'nekobooru-app') return
      asked.push([data.type, data.jobId])
      const type = data.type === 'nekobooru-extension-ping' ? 'nekobooru-extension-pong' : 'nekobooru-sign-in-result'
      window.dispatchEvent(new MessageEvent('message', { source: window, origin: window.location.origin, data: { type, requestId: data.requestId, signIn, ok: true } }))
    }
    window.addEventListener('message', extension)
    try {
      const older = await open()
      await vi.waitFor(() => expect(older.text()).toContain('is an older version'))
      expect(older.text()).not.toContain('Use my browser’s sign-in')
      older.unmount()
      asked.length = 0
      signIn = true
      const wrapper = await open()
      await vi.waitFor(() => expect(wrapper.text()).toContain('Use my browser’s sign-in'))
      expect(wrapper.text().split(error.message)).toHaveLength(2) // once
      expect(asked).toEqual([['nekobooru-extension-ping', undefined]])
      await wrapper.get('.sign-in-offer button').trigger('click')
      await vi.waitFor(() => expect(wrapper.text()).toContain('Answer in the extension’s window'))
      expect(asked[1]).toEqual(['nekobooru-sign-in-request', 'job-1'])
      wrapper.unmount()
    } finally {
      window.removeEventListener('message', extension)
      localStorage.clear()
    }
  })
})

describe('RemoteClipEditor whole video', () => {
  it('downloads the whole video unless trimming is ticked, and remembers the choice', async () => {
    const api = (await import('../api')).default
    localStorage.clear()
    api.createUploadJob = vi.fn().mockResolvedValue({ id: 'job-9', status: 'probing', sourceUrl: 'https://youtu.be/test' })
    const options = { global: { stubs: { TagInput: true, UploadJobProgress: true, RouterLink: true } } }
    const wrapper = mount(RemoteClipEditor, options)
    await flushPromises()
    expect(wrapper.get('.trim-toggle input').element.checked).toBe(false)
    expect(wrapper.findAll('.source-grid input')).toHaveLength(1)
    expect(wrapper.get('.quality-select select').element.value).toBe('original')
    expect(wrapper.get('.load-btn').text()).toBe('Download video')

    await wrapper.get('.source-grid input').setValue('https://youtu.be/test')
    await wrapper.get('.load-btn').trigger('click')
    await flushPromises()
    const [body] = api.createUploadJob.mock.calls[0]
    expect(body).toEqual({ kind: 'remote_clip', sourceUrl: 'https://youtu.be/test', wholeVideo: true, profile: 'original' })
    wrapper.unmount()

    localStorage.removeItem('nekobooru.remoteClipJob')
    const trimming = mount(RemoteClipEditor, options)
    await flushPromises()
    await trimming.get('.trim-toggle input').setValue(true)
    expect(trimming.find('.range-toggle').exists()).toBe(true)
    expect(trimming.get('.quality-select select').element.value).toBe('x-standard')
    expect(trimming.get('.load-btn').text()).toBe('Load selection')
    trimming.unmount()

    const again = mount(RemoteClipEditor, options)
    await flushPromises()
    expect(again.get('.trim-toggle input').element.checked).toBe(true)
    again.unmount()
    localStorage.clear()
  })
})

describe('RemoteClipEditor X-ready without trimming', () => {
  it('sends the chosen quality for an untrimmed download', async () => {
    const api = (await import('../api')).default
    localStorage.clear()
    api.createUploadJob = vi.fn().mockResolvedValue({ id: 'job-x', status: 'probing', sourceUrl: 'https://youtu.be/test' })
    const wrapper = mount(RemoteClipEditor, { global: { stubs: { TagInput: true, UploadJobProgress: true, RouterLink: true } } })
    await flushPromises()
    await wrapper.get('.quality-select select').setValue('x-standard')
    expect(wrapper.get('.trim-toggle').text()).toContain('first 140s')
    await wrapper.get('.source-grid input').setValue('https://youtu.be/test')
    await wrapper.get('.load-btn').trigger('click')
    await flushPromises()
    expect(api.createUploadJob.mock.calls[0][0]).toEqual({ kind: 'remote_clip', sourceUrl: 'https://youtu.be/test', wholeVideo: true, profile: 'x-standard' })
    wrapper.unmount()
    localStorage.clear()
  })
})

describe('RemoteClipEditor restored job', () => {
  it.each([['cancelled', false], ['sample_ready', true]])('a %s trim job leaves trimming ticked: %s', async (status, ticked) => {
    const api = (await import('../api')).default
    localStorage.clear()
    localStorage.setItem('nekobooru.remoteClipJob', 'job-4')
    api.getUploadJob.mockResolvedValue({ id: 'job-4', status, profile: 'original', sourceUrl: 'https://youtu.be/test', source: {}, artifacts: [] })
    globalThis.EventSource = undefined
    const wrapper = mount(RemoteClipEditor, { global: { stubs: { TagInput: true, UploadJobProgress: true, RouterLink: true } } })
    await flushPromises()
    expect(wrapper.get('.trim-toggle input').element.checked).toBe(ticked)
    wrapper.unmount()
    localStorage.clear()
  })
})

describe('RemoteClipEditor quality', () => {
  it('renders at original quality when chosen and shows the source size', async () => {
    const api = (await import('../api')).default
    localStorage.setItem('nekobooru.remoteClipJob', 'job-2')
    api.getUploadJob.mockResolvedValue({
      id: 'job-2',
      status: 'sample_ready',
      revision: 3,
      sourceUrl: 'https://youtu.be/test',
      selection: { startMs: 0, endMs: 10_000 },
      source: { title: 'Clip', provider: 'youtube', durationMs: 60_000, width: 2560, height: 1440 },
      artifacts: [{ id: 'a1', role: 'sample', contentUrl: '/sample.mp4', metadata: { contextStartMs: 0, contextEndMs: 15_000, selectionStartMs: 0, selectionEndMs: 10_000 } }],
    })
    api.renderUploadJob = vi.fn().mockResolvedValue({ id: 'job-2', status: 'rendering' })
    globalThis.EventSource = undefined
    const wrapper = mount(RemoteClipEditor, {
      global: { stubs: { TagInput: true, UploadJobProgress: true, RouterLink: true } },
    })
    await flushPromises()

    expect(wrapper.get('.source-meta').text()).toContain('source 2560×1440')
    const select = wrapper.get('.quality-select select')
    expect(select.text()).toContain('Original (2560×1440, full length)')
    await select.setValue('original')
    await wrapper.get('.render-btn').trigger('click')
    await flushPromises()

    expect(api.renderUploadJob).toHaveBeenCalledWith('job-2', { revision: 3, profile: 'original' })
    wrapper.unmount()
  })

  it('offers the untrimmed original video as-is', async () => {
    const api = (await import('../api')).default
    localStorage.setItem('nekobooru.remoteClipJob', 'job-3')
    api.getUploadJob.mockResolvedValue({
      id: 'job-3',
      status: 'sample_ready',
      revision: 1,
      profile: 'original',
      sourceUrl: 'https://youtu.be/test',
      selection: { startMs: 0, endMs: 179_361 },
      source: { title: 'Clip', provider: 'youtube', durationMs: 179_361, width: 2560, height: 1440, uploaderTag: 'youtube_user_thebluehorizon_ai' },
      artifacts: [
        { id: 'a1', role: 'sample', contentUrl: '/sample.mp4', metadata: { contextStartMs: 0, contextEndMs: 179_361, selectionStartMs: 0, selectionEndMs: 179_361 } },
        { id: 'r1', role: 'render', contentUrl: '/final.mp4', downloadUrl: '/final.mp4', duration: 179.361, width: 2560, height: 1440, fileSize: 1, metadata: { codec: 'av1', passthrough: true } },
      ],
    })
    globalThis.EventSource = undefined
    const wrapper = mount(RemoteClipEditor, {
      global: { stubs: { TagInput: true, UploadJobProgress: true, RouterLink: true } },
    })
    await flushPromises()

    expect(wrapper.get('.render-btn').text()).toBe('Use full video as-is')
    // The uploader's tag is offered in the publish form, like a booru import's user tag.
    expect(wrapper.get('.post-fields').html()).toContain('youtube_user_thebluehorizon_ai')
    expect(wrapper.text()).toContain('Source streams, not re-encoded')
    wrapper.unmount()
  })
})

describe('RemoteClipEditor publish', () => {
  it('keeps the category and spelling of a tag picked from a booru suggestion', async () => {
    const api = (await import('../api')).default
    localStorage.setItem('nekobooru.remoteClipJob', 'job-5')
    api.getUploadJob.mockResolvedValue({
      id: 'job-5',
      status: 'content_ready',
      revision: 2,
      sourceUrl: 'https://youtu.be/test',
      selection: { startMs: 0, endMs: 10_000 },
      source: { title: 'Clip', durationMs: 60_000 },
      artifacts: [
        { id: 'a1', role: 'sample', contentUrl: '/sample.mp4', metadata: { contextStartMs: 0, contextEndMs: 15_000 } },
        { id: 'r1', role: 'render', contentUrl: '/final.mp4', metadata: {} },
      ],
    })
    api.publishUploadJob = vi.fn().mockResolvedValue({ id: 'job-5', status: 'publishing' })
    api.autocomplete = vi.fn().mockResolvedValue([])
    api.autocompleteWithBoorus = vi.fn().mockResolvedValue({ unanswered: [], tags: [
      { name: 'miyu_blue_archive', displayName: 'miyu (blue archive)', category: 'character', remote: true },
    ] })
    globalThis.EventSource = undefined
    const wrapper = mount(RemoteClipEditor, { global: { stubs: { UploadJobProgress: true, RouterLink: true } } })
    await flushPromises()

    await wrapper.get('.post-fields .tag-input input').setValue('miyu')
    await vi.waitFor(() => expect(wrapper.find('.post-fields .suggestions li').exists()).toBe(true))
    await wrapper.get('.post-fields .suggestions li').trigger('mousedown')
    await wrapper.get('.publish-btn').trigger('click')
    await flushPromises()

    expect(api.publishUploadJob.mock.calls[0][1]).toMatchObject({
      tags: ['miyu_blue_archive'],
      tagCategories: { miyu_blue_archive: 'character' },
      tagDisplayNames: { miyu_blue_archive: 'miyu (blue archive)' },
    })
    wrapper.unmount()
    localStorage.clear()
  })
})

describe('UploadJobProgress', () => {
  it('exposes overall and stage progress accessibly', () => {
    const wrapper = mount(UploadJobProgress, {
      props: {
        job: {
          status: 'sampling',
          message: 'Downloading bounded preview range',
          overallProgress: 33,
          metrics: { downloadedBytes: 1024, totalBytes: 4096 },
          stages: [
            { id: 'download', label: 'Download selected range', state: 'running', progress: 51, detail: 'Downloading' },
          ],
        },
      },
      global: { stubs: { RouterLink: true } },
    })

    const bars = wrapper.findAll('[role="progressbar"]')
    expect(bars).toHaveLength(2)
    expect(bars[0].attributes('aria-valuenow')).toBe('33')
    expect(bars[1].attributes('aria-valuenow')).toBe('51')
    expect(wrapper.text()).toContain('1.00 KB / 4.00 KB')
  })
})
