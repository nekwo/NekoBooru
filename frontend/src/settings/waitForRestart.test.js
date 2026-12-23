// @vitest-environment jsdom
import { afterEach, expect, it, vi } from 'vitest'
import { waitForRestart } from './waitForRestart.js'

afterEach(() => {
  vi.useRealTimers()
  vi.unstubAllGlobals()
})

const answer = (instance, restarting) => ({ ok: true, json: async () => ({ status: 'ok', instance, restarting }) })

it('says that the old server still works, then that nobody answers, until the new one does', async () => {
  vi.useFakeTimers()
  const fetch = vi.fn(async () => answer('old', true))
  vi.stubGlobal('fetch', fetch)
  const said = []

  const done = waitForRestart('old', (text) => said.push(text))
  await vi.advanceTimersByTimeAsync(20_000)
  fetch.mockRejectedValue(new TypeError('offline'))
  await vi.advanceTimersByTimeAsync(10_000)
  fetch.mockResolvedValue(answer('new', false))
  await vi.advanceTimersByTimeAsync(250)
  await done
  expect(said).toEqual([
    expect.stringMatching(/loading again.*keep using/),
    expect.stringMatching(/After an update.*database is copied.*keep using/),
    expect.stringMatching(/does not answer for a moment/),
    expect.stringMatching(/does not answer yet.*database is copied/),
  ])
})

it('ends at once when the server gave the restart up', async () => {
  vi.useFakeTimers()
  vi.stubGlobal('fetch', vi.fn(async () => answer('old', true)).mockResolvedValueOnce(answer('old', true)).mockResolvedValue(answer('old', false)))
  const done = expect(waitForRestart('old')).rejects.toThrow('goes on without a restart')
  await vi.advanceTimersByTimeAsync(500)
  await done
})
