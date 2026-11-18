import { ref, reactive } from 'vue'
import { createPinia, setActivePinia } from 'pinia'
import { beforeEach, describe, expect, it, vi } from 'vitest'

vi.mock('../api/client', () => {
  const api = { createPost: vi.fn(async () => ({ id: 9 })) }
  return { api, default: api }
})

import api from '../api/client'
import { useUploadQueue } from './useUploadQueue'

describe('useUploadQueue', () => {
  beforeEach(() => {
    setActivePinia(createPinia())
    api.createPost.mockClear()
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
})
