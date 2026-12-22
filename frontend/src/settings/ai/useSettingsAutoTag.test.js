// @vitest-environment jsdom
import { flushPromises, mount } from '@vue/test-utils'
import { createPinia } from 'pinia'
import { markRaw, ref } from 'vue'
import { expect, it, vi } from 'vitest'

vi.mock('../../api', () => {
  const api = {
    updateAutoTagSettings: vi.fn(async (value) => value),
    getAutoTagStatus: vi.fn(),
    getAutoTagModels: vi.fn(async () => ({ models: [] })),
  }
  return { api, default: api }
})

import api from '../../api'
import SettingsAiCompute from './SettingsAiCompute.vue'
import { useAuthStore } from '../../account/auth.js'
import { useSettingsAutoTag } from './useSettingsAutoTag.js'
import { settingsLayoutKey } from '../parts/useSettingsLayout.js'
import { settingsSearchKey, useSettingsSearch } from '../parts/useSettingsSearch.js'

it('says what to do about a worker that answers but does not work, apart from one that is not there', async () => {
  const pinia = createPinia()
  useAuthStore(pinia).user = { id: 1, username: 'neko', isAdmin: true }
  const autoTag = useSettingsAutoTag()
  autoTag.adoptAutoTagSettings({ remoteEnabled: true, remoteUrl: 'http://worker.test' })
  const wrapper = mount(SettingsAiCompute, {
    // mount() makes its props reactive, which would unwrap these refs.
    props: { autoTag: markRaw(autoTag) },
    global: {
      plugins: [pinia],
      provide: {
        [settingsLayoutKey]: { isSectionOpen: () => true },
        [settingsSearchKey]: useSettingsSearch({
          isAdmin: ref(true), switches: ref({ 'ai-remote': true }), extraWords: ref({}),
        }),
      },
    },
  })

  for (const [error, shown] of [
    ['worker_error_401', 'refused the worker token'],
    ['worker_error_403', 'has no worker token yet'],
    ['worker_error_404', 'too old'],
    ['worker_unreachable: timed out', 'Unreachable'],
  ]) {
    api.getAutoTagStatus.mockResolvedValue({ remote: { url: 'http://worker.test', reachable: false, error } })
    await wrapper.findAll('button').find((b) => b.text() === 'Save and test').trigger('click')
    await flushPromises()
    const text = wrapper.get('[data-setting="ai-remote-url"] [role="status"]').text()
    expect(text).toContain(shown)
    expect(text.includes('Unreachable')).toBe(shown === 'Unreachable')
  }
})
