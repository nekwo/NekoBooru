// @vitest-environment jsdom
import { flushPromises, mount } from '@vue/test-utils'
import { expect, it, vi } from 'vitest'

vi.mock('../api', () => {
  const api = {}
  return { api, default: api }
})

import { api } from '../api'
import AdminLogView from './AdminLogView.vue'

it('tells what admins did in words, an unknown action as it is, and older ones on demand', async () => {
  const at = '2026-12-22T10:00:00'
  api.getAdminLog = vi.fn(async (before) => (before
    ? { entries: [{ id: 3, admin: 'neko', action: 'account_created', about: 'bob', at }], more: false }
    : { entries: [
        { id: 11, admin: 'neko', action: 'password_set', about: 'alice', at },
        { id: 10, admin: 'neko', action: 'account_may_changed', about: 'alice: useAi not allowed', at },
        { id: 9, admin: 'neko', action: 'storage_limit_set', about: 'alice: 5368709120 bytes', at },
        { id: 8, admin: 'neko', action: 'moon_painted', about: 'blue', at },
      ], more: true }))
  const wrapper = mount(AdminLogView)
  await flushPromises()
  const lines = () => wrapper.findAll('.log span').map((line) => line.text())
  expect(lines()).toEqual([
    'neko set a new password for alice',
    'neko changed what alice may do: “Use AI” is not allowed',
    'neko set the storage limit of alice to 5.00 GB',
    'neko moon_painted: blue',
  ])

  await wrapper.get('button').trigger('click')
  await flushPromises()
  expect(api.getAdminLog).toHaveBeenLastCalledWith(8)
  expect(lines().at(-1)).toBe('neko added the account bob')
  expect(wrapper.find('button').exists()).toBe(false)
})
