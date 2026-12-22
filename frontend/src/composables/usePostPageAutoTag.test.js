// @vitest-environment jsdom
import { createPinia, setActivePinia } from 'pinia'
import { ref } from 'vue'
import { beforeEach, describe, expect, it, vi } from 'vitest'

vi.mock('../api/client', () => ({
  default: { applyAutoTags: vi.fn(), getAutoTagStatus: vi.fn(), loadAutoTagModelById: vi.fn(), previewAutoTags: vi.fn() },
}))

import api from '../api/client'
import { usePostPageAutoTag } from './usePostPageAutoTag'

describe('usePostPageAutoTag', () => {
  beforeEach(() => setActivePinia(createPinia()))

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

  it('previews tags for a regular account without loading the models by hand', async () => {
    api.getAutoTagStatus.mockResolvedValue({
      enabled: true,
      dependencies: {},
      models: [{ id: 'wd', name: 'WD Tagger', downloaded: true, runtimeAvailable: true, loaded: false }],
    })
    api.previewAutoTags.mockResolvedValue({ suggestedTags: ['cat'], suggestedSafety: 'safe' })
    const autoTag = usePostPageAutoTag({
      post: ref({ id: 7, tags: [], safety: 'safe' }),
      mediaType: ref('image'),
      mediaViewer: ref(null),
      editedTags: ref([]),
      loadPostAiAnalysis: vi.fn(),
    })

    await autoTag.previewAutoTags()

    expect(api.loadAutoTagModelById).not.toHaveBeenCalled()
    expect(autoTag.autoTagEditedTags.value).toEqual(['cat'])
  })
})
