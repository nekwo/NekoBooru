// @vitest-environment jsdom
import { flushPromises, mount } from '@vue/test-utils'
import { createPinia } from 'pinia'
import { beforeEach, expect, it, vi } from 'vitest'

const { replace } = vi.hoisted(() => ({ replace: vi.fn() }))
vi.mock('vue-router', () => ({ useRouter: () => ({ replace }), useRoute: () => ({ query: {} }) }))

import LoginView from './LoginView.vue'

// What the server answers, by path; [status, body, headers].
let answers

beforeEach(() => {
  replace.mockReset()
  answers = { '/api/auth/status': [200, { hasUsers: true }] }
  globalThis.fetch = vi.fn(async (url) => {
    const [status, body, headers = {}] = answers[url]
    return new Response(JSON.stringify(body), { status, headers })
  })
})

async function open() {
  const wrapper = mount(LoginView, { global: { plugins: [createPinia()] } })
  await flushPromises()
  return wrapper
}

async function send(wrapper, values) {
  for (const [name, value] of Object.entries(values)) await wrapper.get(`input[autocomplete="${name}"]`).setValue(value)
  await wrapper.get('form').trigger('submit')
  await flushPromises()
}

it('says how long to wait after too many attempts', async () => {
  const refused = { detail: { code: 'too_many_attempts', message: 'Too many attempts.', retryAfter: 90 } }
  answers['/api/auth/login'] = [429, refused, { 'Retry-After': '90' }]
  const wrapper = await open()
  await send(wrapper, { username: 'neko', 'current-password': 'guess' })
  expect(wrapper.get('[role="alert"]').text()).toBe('Too many attempts. Try again in 2 minutes.')
  expect(replace).not.toHaveBeenCalled()
})
