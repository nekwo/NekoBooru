// @vitest-environment jsdom
// Settings for people on other servers: invites, and this server's list of boorus.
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
    getListSwitch: vi.fn(async () => ({ taking: true })),
    getListEntries: vi.fn(),
    decideOnEntry: vi.fn(async () => ({ ok: true })),
    applyToList: vi.fn(),
    getMoved: vi.fn(async () => ({ from: null, address: null })),
    sayItMoved: vi.fn(),
  },
}))

import { useAuthStore } from '../account/auth.js'
import { publishingApi } from '../api'
import { settingsLayoutKey, settingsSearchKey, useSettingsSearch } from './parts'
import SettingsBooruApply from './SettingsBooruApply.vue'
import SettingsBooruList from './SettingsBooruList.vue'
import SettingsInvites from './SettingsInvites.vue'
import SettingsServerMoved from './SettingsServerMoved.vue'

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

  it('shows an admin who asked to be listed, warns of a changed key, and never links to anything but a website', async () => {
    const lakes = { id: 1, address: 'https://lakes.example/b/lakes', title: 'Lakes', note: 'Only photos', state: 'asked', keyChanged: true, at: '2026-08-01T10:00:00' }
    publishingApi.getListEntries.mockResolvedValue([
      lakes, { id: 2, address: 'javascript:alert(1)', title: 'Odd', note: '', state: 'listed', keyChanged: false, at: null },
    ])
    const wrapper = await show(SettingsBooruList)
    const [asked, listed] = wrapper.findAll('li')
    expect(asked.get('a').attributes('href')).toBe('https://lakes.example/b/lakes')
    expect(asked.text()).toContain('This may not be the same server as before.')
    expect(listed.text()).not.toContain('may not be the same server')
    expect(listed.find('a').exists()).toBe(false)

    publishingApi.getListEntries.mockResolvedValue([{ ...lakes, state: 'listed', problem: 'closed', checkedAt: '2026-08-03T10:00:00' }])
    await button(asked, 'Put on the list').trigger('click')
    await flushPromises()
    expect(publishingApi.decideOnEntry).toHaveBeenCalledWith(1, 'listed', undefined)
    expect(wrapper.text()).toContain('Nobody is waiting.')
    expect(wrapper.get('li .settings-warning').text()).toMatch(/This booru is closed\..*Nobody is shown it.*last answered on .*2026/s)
    expect(button(wrapper, 'Take off the list')).toBeTruthy()

    publishingApi.getListEntries.mockResolvedValue([
      { ...lakes, state: 'listed', keyChanged: false, title: 'Lewd lakes', titleBefore: 'Lakes', adult: true, saysNotAdult: true },
    ])
    const changed = await show(SettingsBooruList)
    expect(changed.get('li').text()).toContain('It was called “Lakes” when you listed it.')
    await button(changed, 'I have seen it').trigger('click')
    expect(publishingApi.decideOnEntry).toHaveBeenLastCalledWith(1, 'listed', undefined)
    await flushPromises()
    await button(changed, 'Take the adult mark off').trigger('click')
    expect(publishingApi.decideOnEntry).toHaveBeenLastCalledWith(1, 'listed', false)
  })

  it('says that this server moved, and which lists did not hear of it', async () => {
    const wrapper = await show(SettingsServerMoved, { id: 'server-moved' })
    const old = 'https://old.example'
    publishingApi.sayItMoved.mockResolvedValueOnce({ from: old, address: 'https://new.example', told: ['https://a.example'], notTold: ['https://b.example'] })
    await wrapper.get('input').setValue(old)
    await wrapper.get('form').trigger('submit')
    await flushPromises()
    expect(publishingApi.sayItMoved).toHaveBeenCalledWith(old)
    expect(wrapper.text()).toContain('it moved from https://old.example to https://new.example')
    expect(wrapper.text()).toContain('1 list told. These did not take it: https://b.example.')
    publishingApi.sayItMoved.mockResolvedValueOnce({ from: null, address: null, told: [], notTold: [] })
    await button(wrapper, 'Take it back').trigger('click')
    await flushPromises()
    expect(publishingApi.sayItMoved).toHaveBeenLastCalledWith(null)
    expect(button(wrapper, 'Take it back')).toBeUndefined()
  })

  it('keeps what was written when asking another server fails', async () => {
    publishingApi.applyToList.mockRejectedValueOnce(new Error('That server takes no applications.'))
    const wrapper = await show(SettingsBooruApply, { id: 'booru-apply', library: 'mine', open: true })
    await wrapper.get('input').setValue('https://neko.example')
    await wrapper.get('form').trigger('submit')
    await flushPromises()
    expect(publishingApi.applyToList).toHaveBeenCalledWith({ server: 'https://neko.example', note: '', library: 'mine' })
    expect(wrapper.text()).toContain('That server takes no applications.')
    expect(wrapper.get('input').element.value).toBe('https://neko.example')
  })
})
