// @vitest-environment jsdom
import { flushPromises, mount } from '@vue/test-utils'
import { expect, it, vi } from 'vitest'

vi.mock('../api', () => {
  const api = {}
  return { api, default: api }
})

import { api } from '../api'
import AdminBlockedView from './AdminBlockedView.vue'

it('unblocks a file after asking, and tells an empty list from one that failed', async () => {
  api.getBlockedFiles = vi.fn().mockRejectedValueOnce(new Error('offline')).mockResolvedValue([{ sha256: 'ab12' }])
  api.unblockFile = vi.fn(async () => ({ ok: true }))
  const wrapper = mount(AdminBlockedView)
  await flushPromises()
  expect(wrapper.text()).toContain('could not be loaded')
  expect(wrapper.text()).not.toContain('No file is blocked')

  await wrapper.get('button').trigger('click')
  await flushPromises()
  await wrapper.get('.blocked button').trigger('click')
  expect(api.unblockFile).not.toHaveBeenCalled()
  await wrapper.get('.modal').trigger('submit')
  await flushPromises()
  expect(api.unblockFile).toHaveBeenCalledWith('ab12')
  expect(wrapper.text()).toContain('No file is blocked')
})
