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

let signUp

beforeEach(() => {
  api.getUsers = vi.fn(async () => [{ id: 1, username: 'neko', isAdmin: true, isActive: true }, { id: 2, username: 'alice', isActive: true }])
  api.getAuthStatus = vi.fn(async () => ({ hasUsers: true, setupCodeNeeded: false, minPasswordLength: 12 }))
  signUp = { mode: 'code', newAccounts: { storageLimit: null, permissions: { browseBoorus: true, downloadLinks: true, useAi: true, addToServerLibrary: false } } }
  api.getSignUp = vi.fn(async () => signUp)
  api.updateSignUp = vi.fn(async ({ mode = signUp.mode, newAccounts }) => (signUp = { mode, newAccounts: { ...signUp.newAccounts, ...newAccounts } }))
  api.getSignUpCodes = vi.fn(async () => [])
  api.updateUser = vi.fn(async (id, patch) => ({ id, ...patch }))
})

const button = (wrapper, text) => wrapper.findAll('button').find((b) => b.text() === text)

async function open(user = {}) {
  const pinia = createPinia()
  useAuthStore(pinia).user = { id: 1, username: 'neko', isAdmin: true, ...user }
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

it('changes what an account may do and its storage limit, and takes a refused tick back', async () => {
  const may = { browseBoorus: true, downloadLinks: true, useAi: false, addToServerLibrary: false }
  api.getUsers.mockResolvedValue([{ id: 2, username: 'alice', isActive: true, may, storageLimit: null, storageUsed: 3 * 1024 ** 3 }])
  const wrapper = await open()
  expect(wrapper.get('.user-head').text()).toContain('no AI')
  expect(wrapper.get('.user-head').text()).toContain('3.00 GB')
  await openAlice(wrapper)
  const tick = (name) => wrapper.findAll('.user-body .check').find((label) => label.text().includes(name)).get('input')

  api.updateUser.mockRejectedValueOnce(new Error('Not now.'))
  await tick('Download from links').setValue(false)
  await flushPromises()
  expect(api.updateUser).toHaveBeenLastCalledWith(2, { may: { downloadLinks: false } })
  expect(wrapper.get('[role="alert"]').text()).toBe('Not now.')
  expect(tick('Download from links').element.checked).toBe(true)

  await wrapper.get('#limit-2').setValue('2')
  await wrapper.get('.user-body .storage').trigger('submit')
  await flushPromises()
  expect(api.updateUser).toHaveBeenLastCalledWith(2, { storageLimit: 2 * 1024 ** 3 })
  expect(wrapper.get('.user-head').text()).toContain('3.00 GB of 2.00 GB (full)')
  await wrapper.get('#limit-2').setValue('')
  await wrapper.get('.user-body .storage').trigger('submit')
  expect(api.updateUser).toHaveBeenLastCalledWith(2, { storageLimit: null })
})

it('deletes an account only after its name was typed, and says why when it cannot', async () => {
  api.deleteUser = vi.fn().mockRejectedValueOnce(new Error('This account is the server library.')).mockResolvedValue({ ok: true })
  const wrapper = await open()
  await openAlice(wrapper)
  await button(wrapper, 'Delete account').trigger('click')
  const dialog = wrapper.get('.modal')
  expect(dialog.text()).toContain('This stays: what alice added to the server library.')
  await dialog.get('input').setValue('alic')
  await dialog.trigger('submit')
  expect(api.deleteUser).not.toHaveBeenCalled()

  await dialog.get('input').setValue('alice')
  await dialog.trigger('submit')
  await flushPromises()
  expect(dialog.get('[role="alert"]').text()).toBe('This account is the server library.')
  await dialog.trigger('submit')
  await flushPromises()
  expect(api.deleteUser).toHaveBeenLastCalledWith(2)
  expect(wrapper.find('.modal').exists()).toBe(false)
  expect(wrapper.text()).not.toContain('alice')
})

it('lets anyone make an account only once new accounts have a storage limit', async () => {
  const wrapper = await open()
  await wrapper.get('[value="open"]').setValue(true)
  expect(api.updateSignUp).not.toHaveBeenCalled()
  expect(wrapper.get('.first').text()).toContain('how much room does each new account get?')
  await wrapper.get('#limit-first').setValue('5')
  await wrapper.get('.first form').trigger('submit')
  await flushPromises()
  expect(api.updateSignUp).toHaveBeenLastCalledWith({ mode: 'open', newAccounts: { storageLimit: 5 * 1024 ** 3 } })
  expect(wrapper.find('.first').exists()).toBe(false)
  expect(wrapper.get('.mode-now').text()).toBe('Anyone')

  // What the server refuses is said, and the tick goes back.
  const ai = wrapper.findAll('.new-accounts .check').find((label) => label.text().includes('Use AI')).get('input')
  api.updateSignUp.mockRejectedValueOnce(new Error('Not now.'))
  await ai.setValue(false)
  await flushPromises()
  expect(api.updateSignUp).toHaveBeenLastCalledWith({ newAccounts: { permissions: { useAi: false } } })
  expect(wrapper.get('.new-accounts [role="alert"]').text()).toBe('Not now.')
  expect(ai.element.checked).toBe(true)
})

it('warns of a server that lets anyone in without a storage limit', async () => {
  signUp.mode = 'open'
  const wrapper = await open()
  expect(wrapper.get('.section-toggle').attributes('aria-expanded')).toBe('true')
  expect(wrapper.get('.unlimited').text()).toContain('One person could fill the disk')
})

it('makes a sign-up code, shows it once, and withdraws it', async () => {
  const made = { id: 5, label: 'Friends', usesLeft: 3, expiresAt: null, createdAt: '2026-12-22T10:00:00' }
  api.createSignUpCode = vi.fn(async () => ({ ...made, code: 'NEKO-1234' }))
  api.deleteSignUpCode = vi.fn(async () => ({ ok: true }))
  const wrapper = await open()
  const [label, uses, days] = wrapper.findAll('.new-code input')
  await label.setValue('Friends')
  await uses.setValue('3')
  await days.setValue('')
  await wrapper.get('.new-code').trigger('submit')
  await flushPromises()
  expect(api.createSignUpCode).toHaveBeenCalledWith({ label: 'Friends', uses: 3, days: null })
  expect(wrapper.get('.fresh input').element.value).toBe('NEKO-1234')
  // Over plain http there is no navigator.clipboard, as here.
  document.execCommand = vi.fn(() => true)
  await button(wrapper, 'Copy').trigger('click')
  expect(document.execCommand).toHaveBeenCalledWith('copy')
  expect(button(wrapper, 'Copied')).toBeDefined()
  expect(wrapper.get('.codes').text()).toContain('Makes 3 more accounts, with no end')

  await button(wrapper, 'Done').trigger('click')
  expect(wrapper.html()).not.toContain('NEKO-1234')
  await button(wrapper, 'Withdraw').trigger('click')
  await flushPromises()
  expect(api.deleteSignUpCode).toHaveBeenCalledWith(5)
  expect(wrapper.find('.codes').exists()).toBe(false)
})

it('leaves only adding accounts by hand while nobody else uses the server', async () => {
  const may = { browseBoorus: true, downloadLinks: true, useAi: true, addToServerLibrary: false }
  api.getUsers.mockResolvedValue([{ id: 2, username: 'alice', isActive: true, may, storageLimit: null, storageUsed: 3 }])
  const wrapper = await open({ forOthers: false })
  await openAlice(wrapper)
  expect(button(wrapper, 'Add user')).toBeTruthy()
  expect(wrapper.text()).toContain('Use AI')
  for (const hosting of ['Who can make an account', 'Storage limit', 'server library']) expect(wrapper.text()).not.toContain(hosting)
  expect(api.getSignUp).not.toHaveBeenCalled()
})
