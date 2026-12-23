// @vitest-environment jsdom
import { createPinia, setActivePinia } from 'pinia'
import { ref } from 'vue'
import { beforeEach, describe, expect, it, vi } from 'vitest'

vi.mock('../../api', () => ({
  default: {
    getAutoTagSettings: vi.fn(async () => ({ generalThreshold: 0.9 })),
    getAiModelDefaults: vi.fn(async () => ({})),
    getAutoTagRegistry: vi.fn(async () => ({})),
    applyAutoTags: vi.fn(),
    getAutoTagStatus: vi.fn(),
    loadAutoTagModelById: vi.fn(),
    previewAutoTags: vi.fn(),
  },
}))

import api from '../../api'
import { usePostPageAutoTag } from './usePostPageAutoTag.js'

describe('usePostPageAutoTag', () => {
  beforeEach(() => setActivePinia(createPinia()))

  it('applies what the reviewed preview changes and no other tag', async () => {
    const post = ref({ id: 7, tags: ['cat', 'sofa'], safety: 'safe' })
    api.applyAutoTags.mockResolvedValue({ id: 7, tags: ['cat'], safety: 'safe' })
    const autoTag = usePostPageAutoTag({
      post,
      mediaType: ref('image'),
      mediaViewer: ref(null),
      editedTags: ref([]),
      loadPostAiAnalysis: vi.fn(),
    })
    autoTag.autoTagEditedTags.value = ['cat', 'tokai_teio_peak_joy_umamusume']
    autoTag.autoTagSuggestion.value = {
      existingTags: ['cat', 'sofa'],
      categories: { tokai_teio_peak_joy_umamusume: 'character' },
      displayNames: { tokai_teio_peak_joy_umamusume: 'tokai teio (peak joy) (umamusume)' },
    }

    await autoTag.applyAutoTags()

    const body = api.applyAutoTags.mock.calls[0][1]
    expect(body).toMatchObject({ addTags: ['tokai_teio_peak_joy_umamusume'], removeTags: ['sofa'] })
    expect(body.tags).toBeUndefined()
    // Left as it is by then, too: somebody may have changed it meanwhile.
    expect(body).not.toHaveProperty('safety')
    expect(body.categories).toEqual({ tokai_teio_peak_joy_umamusume: 'character' })
    expect(body.displayNames).toEqual({ tokai_teio_peak_joy_umamusume: 'tokai teio (peak joy) (umamusume)' })
  })

  it('previews tags with the saved settings, for a regular account without loading the models by hand', async () => {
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

    // Even when the run starts before the settings asked for with the AI tab are here.
    expect(api.previewAutoTags.mock.calls[0][1].settings.generalThreshold).toBe(0.9)
    expect(api.loadAutoTagModelById).not.toHaveBeenCalled()
    expect(autoTag.autoTagEditedTags.value).toEqual(['cat'])
  })
})
