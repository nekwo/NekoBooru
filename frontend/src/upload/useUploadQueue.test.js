// @vitest-environment jsdom
import { ref, reactive } from 'vue'
import { createPinia, setActivePinia } from 'pinia'
import { beforeEach, describe, expect, it, vi } from 'vitest'

vi.mock('../api', () => {
  const ready = { id: 'job', revision: 1, artifacts: [{ id: 'art', role: 'source' }] }
  const api = {
    createPost: vi.fn(async () => ({ id: 9 })),
    createUploadJob: vi.fn(async () => ready),
    uploadJobContent: vi.fn(async () => ready),
    publishUploadJob: vi.fn(async () => ready),
    getUploadJob: vi.fn(async () => ({ ...ready, status: 'completed', resultPostId: 9 })),
  }
  return { api, default: api }
})

import api from '../api'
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
})
