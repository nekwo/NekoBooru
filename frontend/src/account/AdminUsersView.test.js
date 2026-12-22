// @vitest-environment jsdom
import { flushPromises, mount } from '@vue/test-utils'
import { createPinia } from 'pinia'
import { beforeEach, expect, it, vi } from 'vitest'

vi.mock('../api', () => {
  const api = {}
  return { api, default: api }
})

import { api } from '../api'
import AdminUsersView from './AdminUsersView.vue'
import { useAuthStore } from './auth.js'

beforeEach(() => {
  api.getUsers = vi.fn(async () => [{ id: 1, username: 'neko', isAdmin: true, isActive: true }, { id: 2, username: 'alice', isActive: true }])
  api.getAuthStatus = vi.fn(async () => ({ hasUsers: true, setupCodeNeeded: false, minPasswordLength: 12 }))
  api.updateUser = vi.fn(async (id, patch) => ({ id, ...patch }))
})

const button = (wrapper, text) => wrapper.findAll('button').find((b) => b.text() === text)

async function open() {
  const pinia = createPinia()
  useAuthStore(pinia).user = { id: 1, username: 'neko', isAdmin: true }
  const wrapper = mount(AdminUsersView, { global: { plugins: [pinia] } })
  await flushPromises()
  return wrapper
}

async function openAlice(wrapper) {
  await wrapper.findAll('.user-head').find((head) => head.text().includes('alice')).trigger('click')
}

it('takes a new password only at the length the server asks for', async () => {
  const wrapper = await open()
  await openAlice(wrapper)
  await button(wrapper, 'Set a new password').trigger('click')
  expect(wrapper.get('.modal').text()).toContain('At least 12 characters.')
  const set = button(wrapper, 'Set password')
  await wrapper.get('.modal input').setValue('elevenchars')
  expect(set.attributes('disabled')).toBeDefined()
  await wrapper.get('.modal input').setValue('twelve chars')
  expect(set.attributes('disabled')).toBeUndefined()
})
