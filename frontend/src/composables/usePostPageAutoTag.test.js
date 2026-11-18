import { ref } from 'vue'
import { describe, expect, it, vi } from 'vitest'

vi.mock('../api/client', () => ({
  default: { applyAutoTags: vi.fn() },
}))

import api from '../api/client'
import { usePostPageAutoTag } from './usePostPageAutoTag'

describe('usePostPageAutoTag', () => {
  it('sends the preview display names with the applied tags', async () => {
    const post = ref({ id: 7, tags: [], safety: 'safe' })
    api.applyAutoTags.mockResolvedValue({ id: 7, tags: ['tokai_teio_peak_joy_umamusume'], safety: 'safe' })
    const autoTag = usePostPageAutoTag({
      post,
      mediaType: ref('image'),
      mediaViewer: ref(null),
      editedTags: ref([]),
      loadPostAiAnalysis: vi.fn(),
    })
    autoTag.autoTagEditedTags.value = ['tokai_teio_peak_joy_umamusume']
    autoTag.autoTagSuggestion.value = {
      categories: { tokai_teio_peak_joy_umamusume: 'character' },
      displayNames: { tokai_teio_peak_joy_umamusume: 'tokai teio (peak joy) (umamusume)' },
    }

    await autoTag.applyAutoTags()

    const body = api.applyAutoTags.mock.calls[0][1]
    expect(body.categories).toEqual({ tokai_teio_peak_joy_umamusume: 'character' })
    expect(body.displayNames).toEqual({ tokai_teio_peak_joy_umamusume: 'tokai teio (peak joy) (umamusume)' })
  })
})
