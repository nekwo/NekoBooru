// @vitest-environment jsdom
import { flushPromises, mount, RouterLinkStub } from '@vue/test-utils'
import { createPinia } from 'pinia'
import { expect, it, vi } from 'vitest'

import TermsView from './TermsView.vue'

it('shows the terms as the text they are, never as HTML', async () => {
  const text = 'Be kind.\n<img src=x onerror="steal()"> <b>bold</b>'
  globalThis.fetch = vi.fn(async () => new Response(JSON.stringify({ text })))
  const wrapper = mount(TermsView, { global: { plugins: [createPinia()], stubs: { RouterLink: RouterLinkStub } } })
  await flushPromises()
  expect(wrapper.get('.terms-text').element.textContent).toBe(text)
  expect(wrapper.find('img, b').exists()).toBe(false)
})
