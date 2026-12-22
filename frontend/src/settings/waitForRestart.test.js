// @vitest-environment jsdom
import { afterEach, expect, it, vi } from 'vitest'
import { waitForRestart } from './waitForRestart.js'

afterEach(() => {
  vi.useRealTimers()
  vi.unstubAllGlobals()
})

it('waits past the old server, and past the gap, until the new one answers', async () => {
  vi.useFakeTimers()
  const old = { ok: true, json: async () => ({ status: 'ok', instance: 'old' }) }
  const next = { ok: true, json: async () => ({ status: 'ok', instance: 'new' }) }
  const fetch = vi.fn()
    .mockResolvedValueOnce(old).mockRejectedValueOnce(new TypeError('offline'))
    .mockResolvedValue(next)
  vi.stubGlobal('fetch', fetch)

  const done = waitForRestart('old')
  await vi.advanceTimersByTimeAsync(2000)
  await done
  expect(fetch).toHaveBeenCalledTimes(3)
})
