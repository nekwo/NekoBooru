// @vitest-environment jsdom
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'

const api = vi.hoisted(() => ({
  previewDanbooruAliasSync: vi.fn(),
  applyDanbooruAliasSync: vi.fn(),
}))

vi.mock('../../api/client', () => ({ default: api }))

import DanbooruAliasSync from './DanbooruAliasSync.vue'

const preview = {
  fetched: 41966,
  counts: { merge: 2, rename: 1, alias: 2 },
  items: [
    { alias: 'drunken_goddess_reflux', target: 'pukey_goddess_shot_trick', action: 'merge', posts: 2, targetPosts: 10 },
    { alias: 'wink', target: 'one_eye_closed', action: 'merge', posts: 130, targetPosts: 985 },
    { alias: 'naked_bandage', target: 'naked_bandages', action: 'rename', posts: 15, targetPosts: 0 },
    { alias: 'oh_my_goddess', target: 'aa_megami-sama', action: 'alias', posts: 0, targetPosts: 1 },
    { alias: 'goddess_madoka', target: 'ultimate_madoka', action: 'alias', posts: 0, targetPosts: 6 },
  ],
}

let wrapper

beforeEach(() => {
  api.previewDanbooruAliasSync.mockResolvedValue(preview)
  api.applyDanbooruAliasSync.mockResolvedValue({ merged: 1, renamed: 1, aliased: 2, movedPosts: 2, failed: [] })
  vi.spyOn(window, 'confirm').mockReturnValue(true)
})

afterEach(() => {
  wrapper?.unmount()
  vi.restoreAllMocks()
  vi.clearAllMocks()
})

async function previewed() {
  wrapper = mount(DanbooruAliasSync)
  await wrapper.find('button').trigger('click')
  await flushPromises()
  return wrapper
}

function rowFor(view, alias) {
  return view.findAll('tbody tr').find((row) => row.text().includes(alias))
}

describe('DanbooruAliasSync', () => {
  it('changes nothing until applied, and lists what would move', async () => {
    const view = await previewed()
    expect(api.applyDanbooruAliasSync).not.toHaveBeenCalled()
    expect(view.text()).toContain('41,966 active aliases')
    expect(view.findAll('tbody tr')).toHaveLength(3)
    expect(rowFor(view, 'drunken_goddess_reflux').text()).toContain('moves 2 posts onto it')
    expect(rowFor(view, 'naked_bandage').text()).toContain('renames your tag')
    expect(view.text()).toContain('Add 2 search aliases')
  })

  it('applies only the rows left ticked, plus the search aliases', async () => {
    const view = await previewed()
    await rowFor(view, 'wink').find('input[type="checkbox"]').setValue(false)
    await view.find('.sync-apply').trigger('click')
    await flushPromises()

    const pairs = api.applyDanbooruAliasSync.mock.calls[0][0]
    expect(pairs).toEqual([
      { alias: 'drunken_goddess_reflux', target: 'pukey_goddess_shot_trick' },
      { alias: 'naked_bandage', target: 'naked_bandages' },
      { alias: 'oh_my_goddess', target: 'aa_megami-sama' },
      { alias: 'goddess_madoka', target: 'ultimate_madoka' },
    ])
    expect(view.emitted('applied')).toHaveLength(1)
    expect(view.text()).toContain('Merged 1 tag (2 posts moved)')
  })

  it('can leave the search aliases out', async () => {
    const view = await previewed()
    await view.find('.sync-aliases-toggle input').setValue(false)
    await view.find('.sync-apply').trigger('click')
    await flushPromises()
    expect(api.applyDanbooruAliasSync.mock.calls[0][0].map((pair) => pair.alias)).toEqual([
      'drunken_goddess_reflux',
      'wink',
      'naked_bandage',
    ])
  })

  it('does nothing when the merge is not confirmed', async () => {
    window.confirm.mockReturnValue(false)
    const view = await previewed()
    await view.find('.sync-apply').trigger('click')
    await flushPromises()
    expect(api.applyDanbooruAliasSync).not.toHaveBeenCalled()
  })

  it('select none then a filter then select all picks just the filtered rows', async () => {
    const view = await previewed()
    const toolbar = view.find('.sync-toolbar')
    await toolbar.findAll('button').find((b) => b.text() === 'Select none').trigger('click')
    await toolbar.find('input').setValue('goddess')
    await toolbar.findAll('button').find((b) => b.text() === 'Select all').trigger('click')
    await toolbar.find('input').setValue('')
    await view.find('.sync-aliases-toggle input').setValue(false)
    await view.find('.sync-apply').trigger('click')
    await flushPromises()
    expect(api.applyDanbooruAliasSync.mock.calls[0][0]).toEqual([
      { alias: 'drunken_goddess_reflux', target: 'pukey_goddess_shot_trick' },
    ])
  })

  it('reports a Danbooru failure', async () => {
    api.previewDanbooruAliasSync.mockRejectedValue(new Error("Could not read Danbooru's aliases"))
    const view = await previewed()
    expect(view.find('.sync-error').text()).toContain("Could not read Danbooru's aliases")
  })
})
