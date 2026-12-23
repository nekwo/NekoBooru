// @vitest-environment jsdom
import { ref, reactive } from 'vue'
import { createPinia, setActivePinia } from 'pinia'
import { beforeEach, describe, expect, it, vi } from 'vitest'

vi.mock('../api', () => {
  const ready = { id: 'job', revision: 1, artifacts: [{ id: 'art', role: 'source' }] }
  const api = {
    createPost: vi.fn(async () => ({ id: 9 })),
    deleteUploadJob: vi.fn(async () => null),
    createUploadJob: vi.fn(async () => ready),
    uploadJobContent: vi.fn(async () => ready),
    uploadFile: vi.fn(async () => ({ token: 'big' })),
    publishUploadJob: vi.fn(async () => ready),
    getUploadJob: vi.fn(async () => ({ ...ready, status: 'completed', resultPostId: 9 })),
  }
  return { api, default: api }
})

import api from '../api'
import { useTaggingStore } from '../posts'
import { useUploadQueue } from './useUploadQueue.js'

describe('useUploadQueue', () => {
  beforeEach(() => {
    setActivePinia(createPinia())
    vi.clearAllMocks()
  })

  it('carries the AI preview categories and display names onto the created post', async () => {
    const queue = useUploadQueue({ autoTagUploads: ref(false) })
    queue.uploads.value.push(reactive({
      id: 1,
      token: 'tok',
      tags: ['tokai_teio_peak_joy_umamusume', 'smile'],
      safety: 'safe',
      aiPreviewed: true,
      aiCategories: { tokai_teio_peak_joy_umamusume: 'character', removed_tag: 'character' },
      aiDisplayNames: {
        tokai_teio_peak_joy_umamusume: 'tokai teio (peak joy) (umamusume)',
        removed_tag: 'removed (tag)',
      },
      completed: false,
      error: null,
    }))

    await queue.uploadAll()

    const body = api.createPost.mock.calls[0][0]
    expect(body.tagCategories).toEqual({ tokai_teio_peak_joy_umamusume: 'character' })
    // Only tags still on the upload: the user removed "removed_tag".
    expect(body.tagDisplayNames).toEqual({ tokai_teio_peak_joy_umamusume: 'tokai teio (peak joy) (umamusume)' })
  })

  it('publishes a local file with the same tag metadata', async () => {
    const queue = useUploadQueue({ autoTagUploads: ref(false) })
    queue.uploads.value.push(reactive({
      id: 1,
      file: new File(['x'], 'a.png', { type: 'image/png' }),
      tags: ['tokai_teio_peak_joy_umamusume', 'smile'],
      safety: 'safe',
      aiPreviewed: true,
      aiCategories: { tokai_teio_peak_joy_umamusume: 'character' },
      aiDisplayNames: { tokai_teio_peak_joy_umamusume: 'tokai teio (peak joy) (umamusume)' },
      completed: false,
      error: null,
    }))

    await queue.uploadAll()

    expect(api.publishUploadJob.mock.calls[0][1]).toMatchObject({
      tagCategories: { tokai_teio_peak_joy_umamusume: 'character' },
      tagDisplayNames: { tokai_teio_peak_joy_umamusume: 'tokai teio (peak joy) (umamusume)' },
    })
  })

  it('saves before the AI has looked, and shows the tags once they are there', async () => {
    const queue = useUploadQueue({ autoTagUploads: ref(true) })
    queue.addFiles([new File(['x'], 'a.webm', { type: '' })])
    const [upload] = queue.uploads.value
    api.getUploadJob.mockResolvedValueOnce({ id: 'job', status: 'completed', resultPostId: 9, tagging: 'waiting' })
    await queue.uploadAll()
    expect(api.publishUploadJob.mock.calls[0][1]).toMatchObject({ autoTag: true, tagAfterwards: true })
    expect(upload.completed).toBe(true)
    const tagging = useTaggingStore()
    expect(tagging.states[9].state).toBe('waiting')

    tagging.tagged = { id: 9, tags: ['cat'] }
    expect(upload.tags).toEqual(['cat'])
    tagging.forgetEverything()
  })

  it('sends a file that is too large for a job without one', async () => {
    const queue = useUploadQueue({ autoTagUploads: ref(false) })
    queue.addFiles([new File(['x'], 'a.webm', { type: '' })])
    api.createUploadJob.mockRejectedValueOnce(Object.assign(new Error('Too large'), { detail: { code: 'upload_too_large' } }))
    await queue.uploadAll()
    expect(api.createPost).toHaveBeenCalledWith(expect.objectContaining({ contentToken: 'big' }))
    expect(queue.uploads.value[0]).toMatchObject({ completed: true, postId: 9 })
  })

  it('shows how far a file is, gives it up when asked, and sends it when tried again', async () => {
    const queue = useUploadQueue({ autoTagUploads: ref(false) })
    queue.addFiles([new File(['x'.repeat(200)], 'a.webm', { type: '' })])
    const [upload] = queue.uploads.value
    api.uploadJobContent.mockImplementationOnce((id, file, { onProgress, onWaiting, signal }) => new Promise((_, reject) => {
      onProgress(100)
      onWaiting(true)
      signal.addEventListener('abort', () => reject(new Error('The upload was cancelled.')))
    }))
    const all = queue.uploadAll()
    await vi.waitFor(() => expect(upload.job?.message).toContain('goes on by itself'))
    expect(upload.job).toMatchObject({ overallProgress: 50, canCancel: true, metrics: { downloadedBytes: 100, totalBytes: 200 } })
    await queue.cancelQueueJob(upload)
    await all
    expect(upload.error).toBe('The upload was cancelled.')
    expect(api.deleteUploadJob).toHaveBeenCalledWith('job')
    expect(api.publishUploadJob).not.toHaveBeenCalled()

    await queue.tryAgain(upload)
    expect(upload).toMatchObject({ completed: true, error: null, postId: 9 })
  })
})
