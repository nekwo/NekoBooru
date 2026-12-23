import { describe, expect, it, vi } from 'vitest'
import { askExtension, extensionAbilities } from './index.js'

/** A page in which the extension's script answers with what `answer` makes of a message. */
function pageWith(answer) {
  const listeners = new Set()
  const windowRef = {
    location: { origin: 'http://localhost:8772' },
    addEventListener: (_type, listener) => listeners.add(listener),
    removeEventListener: (_type, listener) => listeners.delete(listener),
    postMessage: vi.fn((message) => queueMicrotask(() => {
      const data = answer(message)
      if (data) for (const listener of [...listeners]) listener({ source: windowRef, origin: windowRef.location.origin, data })
    })),
  }
  return { windowRef, timeoutMs: 20 }
}

describe('talking to the browser extension', () => {
  it('asks it to do something and says why it would not', async () => {
    const reply = (more) => ({ type, requestId }) => type === 'nekobooru-sign-in-request' && { type: 'nekobooru-sign-in-result', requestId, ...more }
    const page = pageWith(reply({ ok: true }))
    await askExtension('sign-in', { jobId: 'j1' }, page)
    expect(page.windowRef.postMessage.mock.calls[0][0]).toMatchObject({ source: 'nekobooru-app', jobId: 'j1' })
    await expect(askExtension('sign-in', {}, pageWith(reply({ ok: false, error: 'Not here.' })))).rejects.toThrow('Not here.')
    await expect(askExtension('sign-in', {}, pageWith(() => null))).rejects.toThrow('did not respond')
  })

  it('knows what it can do only when it answers', async () => {
    expect(await extensionAbilities(pageWith(() => null))).toEqual({})
    const pong = ({ requestId }) => ({ type: 'nekobooru-extension-pong', requestId, reverseSearch: true })
    expect(await extensionAbilities(pageWith(pong))).toMatchObject({ installed: true, reverseSearch: true })
  })
})
