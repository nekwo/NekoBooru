// @vitest-environment jsdom
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'

const { push, autocomplete } = vi.hoisted(() => ({ push: vi.fn(), autocomplete: vi.fn() }))
vi.mock('vue-router', () => ({ useRouter: () => ({ push, currentRoute: { value: { query: {} } } }) }))
vi.mock('../stores/tags', () => ({ useTagsStore: () => ({ autocomplete }) }))
vi.mock('../api/client', () => ({ api: { getAutoTagSettings: async () => ({}) } }))

import SearchBar from './SearchBar.vue'

const THOMAS = { name: 'thomas_aoakumasan', displayName: 'thomas (aoakumasan)', usageCount: 2 }
let wrapper

async function type(text) {
  await wrapper.get('input').setValue(text)
  await vi.advanceTimersByTimeAsync(200)
  await flushPromises()
}

beforeEach(() => {
  vi.useFakeTimers()
  push.mockReset()
  autocomplete.mockReset().mockResolvedValue([])
  wrapper = mount(SearchBar)
})

afterEach(() => {
  wrapper.unmount()
  vi.useRealTimers()
})

describe('SearchBar', () => {
  it('searches a name typed with its bracketed qualifier as one tag', async () => {
    await type('solo thomas (aoakumasan)')
    await wrapper.get('input').trigger('keydown', { key: 'Enter' })

    expect(push).toHaveBeenCalledWith({ path: '/', query: { q: 'solo thomas_(aoakumasan)' } })
  })

  it('suggests and searches the booru spelling, not the flattened name', async () => {
    autocomplete.mockResolvedValue([THOMAS])
    await type('solo thomas (aoa')
    expect(autocomplete.mock.calls[0][0]).toBe('thomas_(aoa')
    expect(wrapper.get('.suggestions .tag-name').text()).toBe('thomas_(aoakumasan)')

    await wrapper.get('.suggestions li').trigger('click')
    expect(push).toHaveBeenCalledWith({ path: '/', query: { q: 'solo thomas_(aoakumasan)' } })
  })

  it('strips only a leading minus for the lookup and keeps it when a tag is picked', async () => {
    await type('k-on')
    expect(autocomplete.mock.calls.at(-1)[0]).toBe('k-on')

    autocomplete.mockResolvedValue([THOMAS])
    await type('solo -thomas')
    expect(autocomplete.mock.calls.at(-1)[0]).toBe('thomas')
    await wrapper.get('.suggestions li').trigger('click')
    expect(push).toHaveBeenCalledWith({ path: '/', query: { q: 'solo -thomas_(aoakumasan)' } })
  })
})
