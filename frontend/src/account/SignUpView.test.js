// @vitest-environment jsdom
import { flushPromises, mount, RouterLinkStub } from '@vue/test-utils'
import { createPinia } from 'pinia'
import { beforeEach, expect, it, vi } from 'vitest'

const { replace } = vi.hoisted(() => ({ replace: vi.fn() }))
vi.mock('vue-router', () => ({ useRouter: () => ({ replace }), useRoute: () => ({ query: {} }) }))

import SignUpView from './SignUpView.vue'

// What the server answers, by path; [status, body].
let answers

beforeEach(() => {
  replace.mockReset()
  answers = { '/api/auth/status': [200, { hasUsers: true, signUp: 'code', hasTerms: true, minPasswordLength: 8 }] }
  globalThis.fetch = vi.fn(async (url) => new Response(JSON.stringify(answers[url][1]), { status: answers[url][0] }))
})

async function open() {
  const wrapper = mount(SignUpView, { global: { plugins: [createPinia()], stubs: { RouterLink: RouterLinkStub } } })
  await flushPromises()
  return wrapper
}

it('makes an account with a code, says why it was refused, and then goes on signed in', async () => {
  const wrapper = await open()
  expect(wrapper.text()).toContain('you agree to the terms of use')
  expect(wrapper.text()).toContain('only the admin can set a new one')

  const send = async (values) => {
    for (const [id, value] of Object.entries(values)) await wrapper.get(`#sign-up-${id}`).setValue(value)
    await wrapper.get('form').trigger('submit')
    await flushPromises()
  }
  await send({ name: 'alice', password: 'long enough', repeated: 'long enoufh', code: 'WRONG' })
  expect(wrapper.get('[role="alert"]').text()).toBe('The two passwords are not the same.')
  expect(fetch).toHaveBeenCalledTimes(1)

  answers['/api/auth/sign-up'] = [403, { detail: { code: 'sign_up_code_wrong', message: 'That code does not work.' } }]
  await send({ repeated: 'long enough' })
  expect(wrapper.get('[role="alert"]').text()).toBe('That code does not work.')
  expect(replace).not.toHaveBeenCalled()

  answers['/api/auth/sign-up'] = [200, { id: 2, username: 'alice' }]
  answers['/api/auth/me'] = [200, { id: 2, username: 'alice' }]
  await send({ code: 'RIGHT' })
  const [, sent] = fetch.mock.calls.findLast(([url]) => url === '/api/auth/sign-up')
  expect(JSON.parse(sent.body)).toEqual({ username: 'alice', password: 'long enough', code: 'RIGHT' })
  expect(replace).toHaveBeenCalledWith('/')
})

it('asks for a code only when one is needed, and offers nothing while sign-up is off', async () => {
  answers['/api/auth/status'][1] = { hasUsers: true, signUp: 'open' }
  const wrapper = await open()
  expect(wrapper.find('form').exists()).toBe(true)
  expect(wrapper.find('#sign-up-code').exists()).toBe(false)
  answers['/api/auth/status'][1] = { hasUsers: true }
  expect((await open()).find('form').exists()).toBe(false)
})
