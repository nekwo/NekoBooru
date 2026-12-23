// @vitest-environment jsdom
// Settings for people on other servers: invites.
import { flushPromises, mount } from '@vue/test-utils'
import { createPinia } from 'pinia'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { ref } from 'vue'

vi.mock('../api', () => ({
  default: {},
  publishingApi: {
    getInvites: vi.fn(async () => ({ invites: [] })),
    makeInvite: vi.fn(),
    takeBackInvite: vi.fn(async () => ({ ok: true })),
  },
}))

import { useAuthStore } from '../account/auth.js'
import { publishingApi } from '../api'
import { settingsLayoutKey, settingsSearchKey, useSettingsSearch } from './parts'
import SettingsInvites from './SettingsInvites.vue'

const show = async (component, props) => {
  const pinia = createPinia()
  useAuthStore(pinia).user = { id: 1, username: 'neko', isAdmin: true, mayPublish: true, mayInvite: true }
  const wrapper = mount(component, {
    props,
    global: {
      plugins: [pinia],
      provide: {
        [settingsLayoutKey]: { isSectionOpen: () => true },
        [settingsSearchKey]: useSettingsSearch({ isAdmin: ref(true), switches: ref({}), extraWords: ref({}) }),
      },
    },
  })
  await flushPromises()
  return wrapper
}
const button = (wrapper, text) => wrapper.findAll('button').find((one) => one.text() === text)

describe('settings for people on other servers', () => {
  afterEach(() => vi.restoreAllMocks())

  it('gives an invite link once, says when it was last used, and takes it back after asking', async () => {
    const wrapper = await show(SettingsInvites, { library: 'mine' })
    expect(wrapper.text()).toContain('Nobody is invited.')

    const kim = { id: 4, label: 'Kim', createdAt: '2026-08-01T10:00:00', expiresAt: '2126-08-08T10:00:00', redeemedAt: null, lastUsedAt: null }
    publishingApi.makeInvite.mockResolvedValueOnce({ ...kim, link: 'https://neko.example/invite#abc' })
    publishingApi.getInvites.mockResolvedValue({ invites: [kim] })
    await wrapper.get('form input').setValue('Kim')
    await wrapper.get('form').trigger('submit')
    await flushPromises()
    expect(publishingApi.makeInvite).toHaveBeenCalledWith('mine', { label: 'Kim', days: 7 })
    expect(wrapper.get('.copy-field input').element.value).toBe('https://neko.example/invite#abc')
    expect(wrapper.get('li').text()).toContain('Not used yet')
    await button(wrapper, 'Done').trigger('click')
    expect(wrapper.html()).not.toContain('abc')

    publishingApi.getInvites.mockResolvedValue({ invites: [{ ...kim, redeemedAt: '2026-08-02T10:00:00', lastUsedAt: '2026-08-09T10:00:00' }] })
    const later = await show(SettingsInvites, { library: 'mine' })
    expect(later.get('li').text()).toMatch(/last looked at on .*2026/)
    const confirm = vi.spyOn(window, 'confirm').mockReturnValueOnce(false).mockReturnValueOnce(true)
    await button(later, 'Take back').trigger('click')
    expect(publishingApi.takeBackInvite).not.toHaveBeenCalled()
    await button(later, 'Take back').trigger('click')
    expect(confirm.mock.calls[1][0]).toContain('What they imported stays with them.')
    expect(publishingApi.takeBackInvite).toHaveBeenCalledWith(4)
  })
})
