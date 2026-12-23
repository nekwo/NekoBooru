// @vitest-environment jsdom
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'

const api = vi.hoisted(() => ({
  getTags: vi.fn(),
  getCategories: vi.fn(),
  getImplications: vi.fn(),
  getAliases: vi.fn(),
  createAlias: vi.fn(),
  deleteTag: vi.fn(),
  deleteAlias: vi.fn(),
}))

vi.mock('../api', () => ({ default: api }))
vi.mock('vue-router', async () => {
  const route = (await import('vue')).reactive({ query: {} })
  return {
    useRoute: () => route,
    useRouter: () => ({ replace: ({ query }) => { route.query = query } }),
  }
})

import { createPinia, setActivePinia } from 'pinia'
import { useAuthStore } from '../account'
import TagsView from './TagsView.vue'

const honoka = {
  id: 7,
  name: 'honoka_dead_or_alive',
  displayName: 'honoka (dead or alive)',
  category: 'character',
  categoryColor: '#0a0',
  usageCount: 1,
}

let wrapper

beforeEach(() => {
  setActivePinia(createPinia())
  api.getTags.mockResolvedValue({ results: [honoka], total: 1 })
  api.getCategories.mockResolvedValue([{ id: 4, name: 'character', color: '#0a0' }])
  api.getImplications.mockResolvedValue([])
  api.getAliases.mockResolvedValue([])
})

afterEach(() => {
  wrapper?.unmount()
  vi.clearAllMocks()
})

async function mountView() {
  wrapper = mount(TagsView, {
    global: { stubs: { TagSearchMenu: true, Pagination: true } },
  })
  await flushPromises()
  return wrapper
}

describe('TagsView search', () => {
  it('keeps the tags of the latest search when an earlier one answers late', async () => {
    const view = await mountView()
    let answerLate
    api.getTags.mockImplementation(({ q }) => (q === 'ho'
      ? new Promise((resolve) => { answerLate = resolve })
      : Promise.resolve({ results: [], total: 0 })))
    vi.useFakeTimers()
    for (const text of ['ho', 'hoshino']) {
      await view.get('input').setValue(text)
      await vi.advanceTimersByTimeAsync(300)
    }
    vi.useRealTimers()
    answerLate({ results: [honoka], total: 1 })
    await flushPromises()
    expect(view.text()).toContain('No tag here matches “hoshino”.')
  })
})

describe('TagsView row actions', () => {
  it('opens the tag on Sankaku with the booru spelling', async () => {
    const view = await mountView()
    const link = view.findAll('a').find((node) => node.text() === 'Open in Sankaku')
    expect(link.attributes('href')).toBe('https://chan.sankakucomplex.com/?tags=honoka_(dead_or_alive)')
    expect(link.attributes('target')).toBe('_blank')
  })

  it("prefers the tag's stored Sankaku name for the Sankaku search", async () => {
    api.getTags.mockResolvedValue({
      results: [{ ...honoka, id: 8, name: 'honoka_doa', displayName: 'honoka (doa)', sankakuName: 'honoka_(dead_or_alive)' }],
      total: 1,
    })
    const view = await mountView()
    const link = view.findAll('a').find((node) => node.text() === 'Open in Sankaku')
    expect(link.attributes('href')).toBe('https://chan.sankakucomplex.com/?tags=honoka_(dead_or_alive)')
  })

  it('aliases the row tag into the typed canonical tag and refreshes', async () => {
    api.createAlias.mockResolvedValue({
      id: 1,
      aliasName: 'honoka_dead_or_alive',
      targetName: 'honoka_doa',
      mergedPosts: 1,
      renamed: false,
    })
    const view = await mountView()
    await view.findAll('button').find((node) => node.text().startsWith('Alias of')).trigger('click')
    await view.find('.alias-row-form input').setValue('honoka_(doa)')
    await view.find('.alias-row-form').trigger('submit')
    await flushPromises()

    expect(api.createAlias).toHaveBeenCalledWith({ alias: 'honoka_dead_or_alive', target: 'honoka_(doa)' }, 'mine')
    expect(api.getTags).toHaveBeenCalledTimes(2)
    expect(view.find('.tags-notice').text()).toBe(
      'Merged 1 post from honoka_dead_or_alive into honoka_doa; the old name is now an alias.',
    )
    expect(view.find('.alias-row-form').exists()).toBe(false)
  })
})

it('lets only an admin look after the server library\'s tags', async () => {
  const serverLibrary = { name: 'everyone', mayAdd: true, mustAdd: false }
  useAuthStore().user = { username: 'neko', isAdmin: false, serverLibrary }
  const view = await mountView()
  expect(view.find('[data-test="managed-library"]').exists()).toBe(false)
  // Only their own: the tags of a library somebody shares cannot be changed here.
  expect(api.getTags).toHaveBeenLastCalledWith(expect.objectContaining({ library: 'mine' }))

  useAuthStore().user = { username: 'admin', isAdmin: true, serverLibrary }
  await flushPromises()
  expect(api.getTags).toHaveBeenLastCalledWith(expect.objectContaining({ library: 'mine' }))
  await view.get('[data-test="managed-library"]').setValue('server')
  await flushPromises()
  for (const list of [api.getTags, api.getImplications, api.getAliases]) {
    expect(list).toHaveBeenLastCalledWith(expect.objectContaining({ library: 'server' }))
  }
  expect(api.getCategories).toHaveBeenLastCalledWith('server')

  vi.spyOn(window, 'confirm').mockReturnValue(true)
  await view.findAll('button').find((node) => node.text() === 'Delete').trigger('click')
  expect(api.deleteTag).toHaveBeenCalledWith('honoka_dead_or_alive', 'server', undefined)
})

it('asks again before it deletes a tag that keeps posts out of a public booru', async () => {
  const detail = { code: 'closes_booru', booru: { name: 'lakes', title: 'Lakes' } }
  api.deleteTag.mockReset().mockRejectedValue(Object.assign(new Error('closes'), { status: 409, detail }))
  const ask = vi.spyOn(window, 'confirm').mockReset().mockReturnValueOnce(true).mockReturnValueOnce(false).mockReturnValue(true)
  const view = await mountView()
  const remove = async () => {
    await view.findAll('button').find((node) => node.text() === 'Delete').trigger('click')
    await flushPromises()
  }
  await remove()
  expect(ask.mock.calls[1][0]).toContain('“Lakes” leaves out posts with this tag')
  expect(api.deleteTag).toHaveBeenCalledTimes(1)

  api.deleteTag.mockRejectedValueOnce(Object.assign(new Error('closes'), { status: 409, detail })).mockResolvedValueOnce({ ok: true })
  await remove()
  expect(api.deleteTag).toHaveBeenLastCalledWith('honoka_dead_or_alive', 'mine', { closeBooru: true })
  expect(view.text()).not.toContain('honoka_dead_or_alive')
})

it.each([
  ['closes_booru', 'closeBooru', 'leaves out the posts of the tag that became this alias'],
  ['shows_posts', 'showPosts', 'leaves out the posts this alias stands for. Without the alias, visitors see these posts'],
])('asks before it deletes an alias that keeps posts out of a public booru: %s', async (code, answer, question) => {
  const detail = { code, booru: { name: 'lakes', title: 'Lakes' } }
  api.getAliases.mockResolvedValue([{ id: 3, aliasName: 'uncles', targetName: 'clan' }])
  api.deleteAlias.mockImplementation(async (id, library, sure) => {
    if (!sure?.[answer]) throw Object.assign(new Error(code), { status: 409, detail })
  })
  const ask = vi.spyOn(window, 'confirm').mockReset().mockReturnValueOnce(false).mockReturnValue(true)
  const view = await mountView()
  await view.get('.alias-item button').trigger('click')
  await flushPromises()
  expect(ask.mock.calls[0][0]).toContain(`“Lakes” ${question}`)
  expect(view.find('.alias-item').exists()).toBe(true)
  await view.get('.alias-item button').trigger('click')
  await flushPromises()
  expect(api.deleteAlias).toHaveBeenLastCalledWith(3, 'mine', { [answer]: true })
  expect(view.find('.alias-item').exists()).toBe(false)
})
