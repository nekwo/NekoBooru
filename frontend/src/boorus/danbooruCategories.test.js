import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import {
  DANBOORU_CATEGORY_TTL_MS,
  createDanbooruCategoryResolver,
} from './danbooruCategories.js'

function jsonResponse(body, status = 200) {
  return { ok: status >= 200 && status < 300, status, headers: new Headers(), json: async () => body }
}

function memoryStorage() {
  const data = {}
  return {
    getItem: (key) => (key in data ? data[key] : null),
    setItem: (key, value) => { data[key] = String(value) },
  }
}

// A fake Danbooru: answers name_comma lookups from `known` (name -> number).
function fakeDanbooru(known = {}) {
  return vi.fn(async (url) => {
    const params = new URL(url).searchParams
    const names = params.get('search[name_comma]').split(',')
    return jsonResponse(names.filter((name) => name in known).map((name) => ({ name, category: known[name] })))
  })
}

// Batches, throttling and the category map: danbooruCategories.fixture.test.js.
describe('danbooruCategories', () => {
  let clock = 1_000_000
  const now = () => clock

  beforeEach(() => {
    clock = 1_000_000
  })

  afterEach(() => {
    vi.useRealTimers()
  })

  it('answers repeated names from the cache for a day, across page loads', async () => {
    const storage = memoryStorage()
    const fetch = fakeDanbooru({ templus: 1 })
    const first = createDanbooruCategoryResolver({ fetch, storage, now })
    expect(await first.resolve(['templus', 'solo'])).toEqual({ templus: 'artist', solo: 'general' })
    expect(await first.resolve(['solo', 'templus'])).toEqual({ templus: 'artist', solo: 'general' })
    expect(fetch).toHaveBeenCalledTimes(1)
    // A lookup carries neither cookies nor this instance's address.
    expect(fetch.mock.calls[0][1]).toMatchObject({ credentials: 'omit', referrerPolicy: 'no-referrer' })

    // A new page with the same storage reuses the answers...
    const second = createDanbooruCategoryResolver({ fetch, storage, now })
    clock += DANBOORU_CATEGORY_TTL_MS - 1
    expect(await second.resolve(['templus'])).toEqual({ templus: 'artist' })
    expect(fetch).toHaveBeenCalledTimes(1)

    // ...until they are a day old.
    clock += 1
    expect(await second.resolve(['templus'])).toEqual({ templus: 'artist' })
    expect(fetch).toHaveBeenCalledTimes(2)
  })

  it('leaves a failed batch out, never throws, and asks again next time', async () => {
    const fetch = vi.fn()
      .mockRejectedValueOnce(new TypeError('Failed to fetch'))
      .mockResolvedValueOnce(jsonResponse({ message: 'down' }, 502))
      .mockResolvedValueOnce(jsonResponse('not a list'))
      .mockImplementation(fakeDanbooru({ templus: 1 }))
    const { resolve } = createDanbooruCategoryResolver({ fetch, storage: null, now })

    expect(await resolve(['templus'])).toEqual({})
    expect(await resolve(['templus'])).toEqual({})
    expect(await resolve(['templus'])).toEqual({})
    expect(await resolve(['templus'])).toEqual({ templus: 'artist' })
    expect(fetch).toHaveBeenCalledTimes(4)
  })

  it('gives up on a request that outlives its timeout or an abort', async () => {
    vi.useFakeTimers()
    const hanging = vi.fn((url, { signal }) => new Promise((_, reject) => {
      signal.addEventListener('abort', () => reject(Object.assign(new Error('aborted'), { name: 'AbortError' })))
    }))
    const { resolve } = createDanbooruCategoryResolver({ fetch: hanging, storage: null, now, timeoutMs: 5000 })
    const timed = resolve(['templus'])
    await vi.advanceTimersByTimeAsync(5000)
    expect(await timed).toEqual({})

    const controller = new AbortController()
    const aborted = resolve(['a', 'b'], { signal: controller.signal })
    controller.abort()
    expect(await aborted).toEqual({})
    expect(hanging).toHaveBeenCalledTimes(2)
  })

  it('survives unreadable storage', async () => {
    const storage = {
      getItem: () => { throw new Error('blocked') },
      setItem: () => { throw new Error('quota') },
    }
    const fetch = fakeDanbooru({ templus: 1 })
    const { resolve } = createDanbooruCategoryResolver({ fetch, storage, now })
    expect(await resolve(['templus'])).toEqual({ templus: 'artist' })
    expect(await resolve(['templus'])).toEqual({ templus: 'artist' })
    expect(fetch).toHaveBeenCalledTimes(1)
  })
})
