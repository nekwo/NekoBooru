// @vitest-environment jsdom
import { flushPromises, mount } from '@vue/test-utils'
import { describe, expect, it, vi } from 'vitest'
import { defineComponent, h, ref } from 'vue'

import PostSemanticDescription from './PostSemanticDescription.vue'
import { usePostPageAiAnalysis } from '../../composables/usePostPageAiAnalysis'

vi.mock('../../api/client', () => ({
  default: {
    addManualPostAiAnalysis: vi.fn(),
  },
}))

describe('adding a semantic description', () => {
  it('lets a post without one get a hand-written description', async () => {
    const api = (await import('../../api/client')).default
    api.addManualPostAiAnalysis.mockResolvedValue({
      results: [{ id: 1, modelId: 'manual', modelName: 'Manual', profile: 'manual', rationale: 'A cat asleep', summary: 'A cat asleep' }],
    })
    // Mounted through a host, as PostView does: mount() props are made deeply reactive,
    // which would unwrap the composable's refs.
    const Host = defineComponent({
      setup() {
        const analysis = usePostPageAiAnalysis({ post: ref({ id: 7 }) })
        return () => h(PostSemanticDescription, { analysis })
      },
    })
    const wrapper = mount(Host)

    await wrapper.get('.semantic-description-empty button').trigger('click')
    await wrapper.get('textarea').setValue('A cat asleep')
    await wrapper.findAll('.semantic-description-actions button')[1].trigger('click')
    await flushPromises()

    expect(api.addManualPostAiAnalysis).toHaveBeenCalledWith(7, { description: 'A cat asleep' })
    expect(wrapper.text()).toContain('A cat asleep')
    expect(wrapper.find('.semantic-description-empty').exists()).toBe(false)
  })
})
