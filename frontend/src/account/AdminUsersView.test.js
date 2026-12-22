// @vitest-environment jsdom
import { flushPromises, mount } from '@vue/test-utils'
import { createPinia } from 'pinia'
import { expect, it, vi } from 'vitest'

vi.mock('../api', () => {
  const api = {
    getUsers: vi.fn(async () => [{ id: 2, username: 'alice', isActive: true }]),
    getAuthStatus: vi.fn(async () => ({ hasUsers: true, setupCodeNeeded: false, minPasswordLength: 12 })),
  }
  return { api, default: api }
})

import AdminUsersView from './AdminUsersView.vue'

it('takes a new password only at the length the server asks for', async () => {
  const wrapper = mount(AdminUsersView, { global: { plugins: [createPinia()] } })
  await flushPromises()
  await wrapper.findAll('button').find((b) => b.text() === 'Reset password').trigger('click')
  expect(wrapper.get('.modal').text()).toContain('At least 12 characters.')
  const reset = wrapper.findAll('.modal button').find((b) => b.text() === 'Reset')
  await wrapper.get('.modal input').setValue('elevenchars')
  expect(reset.attributes('disabled')).toBeDefined()
  await wrapper.get('.modal input').setValue('twelve chars')
  expect(reset.attributes('disabled')).toBeUndefined()
})
