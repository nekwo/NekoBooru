// @vitest-environment jsdom
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'
import { createPinia } from 'pinia'

const { push, autocomplete, autocompleteWithBoorus } = vi.hoisted(() => ({ push: vi.fn(), autocomplete: vi.fn(), autocompleteWithBoorus: vi.fn() }))
vi.mock('vue-router', () => ({ useRouter: () => ({ push, currentRoute: { value: { query: {} } } }) }))
vi.mock('../tags/tags.js', () => ({ useTagsStore: () => ({ autocomplete, autocompleteWithBoorus }) }))
vi.mock('../api', () => ({ api: { getAutoTagSettings: async () => ({}) } }))

import SearchBar from './SearchBar.vue'
import { useAuthStore } from '../account'
import { useRemoteSourcesStore } from '../boorus'
import { usePostsStore } from '../posts'

const THOMAS = { name: 'thomas_aoakumasan', displayName: 'thomas (aoakumasan)', usageCount: 2 }
let wrapper
let pinia

async function type(text) {
  wrapper.get('input').element.focus()
  await wrapper.get('input').setValue(text)
  await vi.advanceTimersByTimeAsync(200)
  await flushPromises()
}

function searchBoorus() {
  useAuthStore(pinia).user = { canBrowseBoorus: true }
  useRemoteSourcesStore(pinia).toggle('danbooru')
}

beforeEach(() => {
  localStorage.clear()
  vi.useFakeTimers()
  push.mockReset()
  autocomplete.mockReset().mockResolvedValue([])
  autocompleteWithBoorus.mockReset().mockResolvedValue({ tags: [], unanswered: [] })
  pinia = createPinia()
  wrapper = mount(SearchBar, { attachTo: document.body, global: { plugins: [pinia] } })
})

afterEach(() => {
  wrapper.unmount()
  vi.useRealTimers()
})

describe('SearchBar', () => {
  it('closes the suggestions when focus leaves, even if the lookup answers later', async () => {
    autocomplete.mockResolvedValue([THOMAS])
    await type('thomas')
    expect(wrapper.find('.suggestions').exists()).toBe(true)

    wrapper.get('input').element.blur()
    await flushPromises()
    expect(wrapper.find('.suggestions').exists()).toBe(false)

    await wrapper.get('input').setValue('thomas_')
    await vi.advanceTimersByTimeAsync(200)
    expect(wrapper.find('.suggestions').exists()).toBe(false)
  })

  it('suggests from and searches in the library chosen on the home page', async () => {
    usePostsStore(pinia).setLibrary('user:alice')
    await type('solo')
    await wrapper.get('input').trigger('keydown', { key: 'Enter' })
    expect(autocomplete).toHaveBeenLastCalledWith('solo', expect.objectContaining({ library: 'user:alice' }))
    expect(push).toHaveBeenLastCalledWith({ path: '/', query: { q: 'solo', library: 'user:alice' } })
  })

  it('keeps focus while a suggestion is being pressed', async () => {
    autocomplete.mockResolvedValue([THOMAS])
    await type('thomas')
    const press = new MouseEvent('mousedown', { bubbles: true, cancelable: true })
    wrapper.get('.suggestions li').element.dispatchEvent(press)
    expect(press.defaultPrevented).toBe(true)
  })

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

  it('searches what was typed when Enter comes before its suggestions', async () => {
    autocomplete.mockResolvedValue([{ name: 'lantern', usageCount: 2 }])
    await type('lan')
    await wrapper.get('input').setValue('landscape')
    await wrapper.get('input').trigger('keydown', { key: 'Enter' })
    expect(push).toHaveBeenLastCalledWith({ path: '/', query: { q: 'landscape' } })

    await vi.advanceTimersByTimeAsync(200)
    expect(wrapper.find('.suggestions').exists()).toBe(false)
  })

  it('searches the boorus for a typed tag the library lacks, not for a similar one it has', async () => {
    autocomplete.mockResolvedValue([{ name: 'hatsune_miku_append', displayName: 'hatsune miku (append)', usageCount: 2 }])
    const enter = () => wrapper.get('input').trigger('keydown', { key: 'Enter' })
    await type('hatsune_miku')
    await enter()
    expect(push.mock.lastCall[0].query.q).toBe('hatsune_miku_(append)')

    searchBoorus()
    await type('hatsune_miku')
    await enter()
    expect(push.mock.lastCall[0].query.q).toBe('hatsune_miku')
    await type('hatsune_miku_append')
    await enter()
    expect(push.mock.lastCall[0].query.q).toBe('hatsune_miku_(append)')
  })

  it('suggests tags the library lacks while boorus are searched', async () => {
    const LANDSCAPE = { name: 'landscape', usageCount: 0, remote: true, remoteCount: 10744, source: 'danbooru' }
    autocompleteWithBoorus.mockResolvedValue({ tags: [LANDSCAPE], unanswered: [] })
    await type('landsc')
    expect(wrapper.find('.suggestions').exists()).toBe(false)

    searchBoorus()
    await type('landsca')
    expect(wrapper.get('.suggestions li').text()).toContain('danbooru 10.7k')
    await wrapper.get('.suggestions li').trigger('click')
    expect(push.mock.lastCall[0].query.q).toBe('landscape')
  })

  it('puts a booru tag that fits better first, except above a row that is already chosen', async () => {
    const own = [{ name: 'lands_end', usageCount: 1 }, { name: 'landscaping', usageCount: 2 }]
    const names = () => wrapper.findAll('.suggestions .tag-name').map((name) => name.text())
    let answer
    autocomplete.mockResolvedValue(own)
    autocompleteWithBoorus.mockImplementation(() => new Promise((resolve) => { answer = resolve }))
    const tags = [{ name: 'lands', remote: true, remoteCount: 5, source: 'gelbooru' }, ...own]
    searchBoorus()

    await type('lands')
    answer({ tags, unanswered: ['danbooru'] })
    await flushPromises()
    expect(names()).toEqual(['lands', 'lands_end', 'landscaping'])
    expect(wrapper.get('.suggestions').text()).toContain('Danbooru did not answer')

    await type('end')
    await wrapper.get('input').trigger('keydown', { key: 'ArrowDown' })
    answer({ tags: [{ ...tags[0], name: 'end' }, ...own], unanswered: [] })
    await flushPromises()
    expect(names()).toEqual(['lands_end', 'end', 'landscaping'])
    expect(wrapper.get('.suggestions .selected').text()).toContain('lands_end')
  })

  it('keeps the booru tags that still fit while the next letters are looked up', async () => {
    const remote = (name) => ({ name, remote: true, remoteCount: 5, source: 'danbooru' })
    const names = () => wrapper.findAll('.suggestions .tag-name').map((name) => name.text())
    let answer
    autocompleteWithBoorus.mockResolvedValueOnce({ tags: [remote('landscape'), remote('landmine')], unanswered: [] })
    searchBoorus()
    await type('land')
    expect(names()).toEqual(['landscape', 'landmine'])

    autocomplete.mockResolvedValue([{ name: 'lands_end', usageCount: 1 }])
    autocompleteWithBoorus.mockImplementation(() => new Promise((resolve) => { answer = resolve }))
    await type('lands')
    expect(names()).toEqual(['lands_end', 'landscape'])

    // The server asks no booru when too many letters came at once.
    answer({ tags: [{ name: 'lands_end', usageCount: 1 }], unanswered: [] })
    await flushPromises()
    expect(names()).toEqual(['lands_end', 'landscape'])
  })

  it('searches while typing for a tag that no suggestion fits, too', async () => {
    localStorage.setItem('nekobooru.searchPredictionEnabled', 'true')
    autocomplete.mockImplementation(async (word) => (word === 'lan' ? [{ name: 'lantern', usageCount: 2 }] : []))
    await type('lan')
    expect(push.mock.lastCall[0].query.q).toBe('lantern')
    await type('landscape')
    expect(push.mock.lastCall[0].query.q).toBe('landscape')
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
