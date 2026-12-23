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
    ? { entries: [{ id: 1, admin: 'neko', action: 'account_created', about: 'bob', at }], more: false }
    : { entries: [
        { id: 15, admin: 'neko', action: 'extension_defaults_changed', about: 'saveTweetTag off, saveMediaUrl on', at },
        { id: 14, admin: 'neko', action: 'ytdlp_updates_set', about: 'startup_pinned 2026.03.17', at },
        { id: 13, admin: 'neko', action: 'ytdlp_update_started', about: 'latest', at },
        { id: 12, admin: 'neko', action: 'server_address_changed', about: '0.0.0.0:9999', at },
        { id: 11, admin: 'neko', action: 'password_set', about: 'alice', at },
        { id: 10, admin: 'neko', action: 'account_may_changed', about: 'alice: useAi not allowed', at },
        { id: 9, admin: 'neko', action: 'storage_limit_set', about: 'alice: 5368709120 bytes', at },
        { id: 7, admin: 'neko', action: 'image_cdn_set', about: 'https://pics.example, 24 h', at },
        { id: 6, admin: 'neko', action: 'image_cdn_set', about: 'off', at },
        { id: 5, admin: 'neko', action: 'publishing_on', about: '', at },
        { id: 4, admin: 'neko', action: 'server_booru_published', about: 'lakes', at },
        { id: 3, admin: 'neko', action: 'ai_settings_changed', about: 'enabled', at },
        { id: 2, admin: 'neko', action: 'moon_painted', about: 'blue', at },
      ], more: true }))
  const wrapper = mount(AdminLogView)
  await flushPromises()
  const lines = () => wrapper.findAll('.log span').map((line) => line.text())
  expect(lines()).toEqual([
    'neko changed what the browser extension saves: post ID as a tag off, file address on',
    'neko had yt-dlp 2026.03.17 installed on startup',
    'neko started updating yt-dlp to the latest version',
    'neko changed the server’s network settings: 0.0.0.0:9999',
    'neko set a new password for alice',
    'neko changed what alice may do: “Use AI” is not allowed',
    'neko set the storage limit of alice to 5.00 GB',
    'neko set the image CDN: https://pics.example, links work for 24 h',
    'neko turned off the image CDN',
    'neko allowed accounts to publish posts',
    'neko opened the server library’s public booru “lakes” to everyone',
    'neko changed the AI settings: enabled',
    'neko moon_painted: blue',
  ])

  await wrapper.get('button').trigger('click')
  await flushPromises()
  expect(api.getAdminLog).toHaveBeenLastCalledWith(2)
  expect(lines().at(-1)).toBe('neko added the account bob')
  expect(wrapper.find('button').exists()).toBe(false)
})
