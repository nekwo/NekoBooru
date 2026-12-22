// @vitest-environment jsdom
import { flushPromises, mount, RouterLinkStub } from '@vue/test-utils'
import { createPinia } from 'pinia'
import { afterEach, expect, it, vi } from 'vitest'

vi.mock('../api', () => {
  const api = {
    getDashboard: vi.fn(async () => ({
      totals: {}, types: {}, safety: {}, uploadsByMonth: [], topTags: [], tagsByCategory: [],
      oldestPost: '2026-03-02T02:30:00', newestPost: null,
    })),
  }
  return { api, default: api }
})

import StatsView from './StatsView.vue'

const { TZ } = process.env
afterEach(() => {
  if (TZ === undefined) delete process.env.TZ
  else process.env.TZ = TZ
})

it('shows the day a post was added where you are, not in UTC', async () => {
  process.env.TZ = 'America/New_York'
  const wrapper = mount(StatsView, { global: { plugins: [createPinia()], stubs: { RouterLink: RouterLinkStub } } })
  await flushPromises()
  // Half past two at night in UTC is the evening before.
  expect(wrapper.get('.kv').text()).toContain(new Date(2026, 2, 1).toLocaleDateString())
})
