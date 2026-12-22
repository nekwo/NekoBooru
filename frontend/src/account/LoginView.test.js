// @vitest-environment jsdom
import { flushPromises, mount, RouterLinkStub } from '@vue/test-utils'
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
  const wrapper = mount(LoginView, { global: { plugins: [createPinia()], stubs: { RouterLink: RouterLinkStub } } })
  await flushPromises()
  return wrapper
}

const linksOf = (wrapper) => wrapper.findAllComponents(RouterLinkStub).map((link) => link.props('to'))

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

it('asks for the setup code only when the server wants one, and shows why it was refused', async () => {
  answers['/api/auth/status'] = [200, { hasUsers: false }]
  expect((await open()).find('#setup-code').exists()).toBe(false)

  answers['/api/auth/status'] = [200, { hasUsers: false, setupCodeNeeded: true, minPasswordLength: 8 }]
  answers['/api/auth/bootstrap-admin'] = [403, { detail: { code: 'setup_code_wrong', message: 'That is not the setup code.' } }]
  const wrapper = await open()
  await wrapper.get('#setup-code').setValue('WRONG')
  await send(wrapper, { username: 'neko', 'new-password': 'long enough' })
  expect(JSON.parse(fetch.mock.lastCall[1].body)).toEqual({ username: 'neko', password: 'long enough', setupCode: 'WRONG' })
  expect(wrapper.get('[role="alert"]').text()).toBe('That is not the setup code.')
})

it('links the terms and the sign-up page only when the server has them', async () => {
  expect(linksOf(await open())).toEqual([])
  answers['/api/auth/status'] = [200, { hasUsers: true, hasTerms: true, signUp: 'off' }]
  expect(linksOf(await open())).toEqual(['/terms'])
  answers['/api/auth/status'] = [200, { hasUsers: true, hasTerms: false, signUp: 'open' }]
  expect(linksOf(await open())).toEqual([{ path: '/sign-up', query: {} }])
})
