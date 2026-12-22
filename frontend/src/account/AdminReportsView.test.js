// @vitest-environment jsdom
import { flushPromises, mount } from '@vue/test-utils'
import { createPinia } from 'pinia'
import { expect, it, vi } from 'vitest'

vi.mock('../api', () => {
  const api = { reportFileUrl: (id) => `/api/admin/reports/${id}/file` }
  return { api, default: api }
})

import { api } from '../api'
import AdminReportsView from './AdminReportsView.vue'

const REPORT = { id: 1, post: { id: 70 }, owner: 'alice', reportedBy: 'bob', reason: 'That is me.', at: '2026-12-22T10:00:00' }

it('shows what was reported and why, and removes and blocks it only once asked twice', async () => {
  api.getReports = vi.fn(async () => [REPORT, { ...REPORT, id: 2, reportedBy: 'carol' }, { ...REPORT, id: 3, post: { id: 71 }, reason: 'Boring' }])
  api.dismissReport = vi.fn(async () => ({ ok: true }))
  api.removeReportedPost = vi.fn(async () => ({ removed: 1, otherCopies: 2 }))
  const wrapper = mount(AdminReportsView, { global: { plugins: [createPinia()] } })
  await flushPromises()
  const cards = () => wrapper.findAll('.report')
  const press = async (card, text) => {
    await card.findAll('button').find((b) => b.text() === text).trigger('click')
  }
  expect(cards()).toHaveLength(3)
  expect(cards()[0].get('img').attributes('src')).toBe('/api/admin/reports/1/file')
  expect(cards()[0].text()).toContain('That is me.')
  expect(cards()[0].text()).toMatch(/library of alice.*Reported by bob/s)

  await press(cards()[0], 'Remove and block')
  expect(api.removeReportedPost).not.toHaveBeenCalled()
  await wrapper.get('.modal').trigger('submit')
  await flushPromises()
  expect(api.removeReportedPost).toHaveBeenCalledWith(70, { block: true, everywhere: false })
  expect(wrapper.text()).toContain('Removed and blocked. The same file is still in 2 other libraries.')
  // Both reports about that post are closed.
  expect(cards()).toHaveLength(1)

  await press(cards()[0], 'Dismiss')
  await wrapper.get('.modal').trigger('submit')
  await flushPromises()
  expect(api.dismissReport).toHaveBeenCalledWith(3)
  expect(wrapper.text()).toContain('No open reports.')
})
