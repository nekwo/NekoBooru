import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import { ApiError } from '../../api/request.js'
import { RemoteSearchError } from '../sites/types.js'
import { useImportQueue } from './useImportQueue.js'

function remotePost(site, id, extra = {}) {
  return {
    key: `${site}:${id}`,
    site,
    id: String(id),
    postUrl: `https://${site}.example/posts/${id}`,
    thumbUrl: null,
    sampleUrl: null,
    fileUrl: `https://cdn.${site}.example/original/${id}.png`,
    fileExt: 'png',
    mediaType: 'image',
    safety: 'safe',
    rawRating: 'g',
    tags: ['1girl'],
    tagCategories: { '1girl': 'general' },
    tagDisplayNames: {},
    source: null,
    unavailable: null,
    referer: `https://${site}.example/`,
    ...extra,
  }
}

function httpError(status, message, detail = message) {
  const retryAfter = detail && typeof detail === 'object' ? detail.retryAfter : null
  return new ApiError(message, { kind: 'http', status, detail, retryAfterMs: retryAfter ? retryAfter * 1000 : null })
}

function deferred() {
  let resolve
  let reject
  const promise = new Promise((res, rej) => {
    resolve = res
    reject = rej
  })
  return { promise, resolve, reject }
}

function fakeApi(overrides = {}) {
  let nextId = 100
  return {
    fetchFromUrl: vi.fn(async ({ url }) => ({ token: `tok:${url}` })),
    getFromUrlProgress: vi.fn(async () => ({ received: 0, total: 0, done: false })),
    createPost: vi.fn(async () => ({ id: nextId++ })),
    getPost: vi.fn(async (id) => ({ id, tags: ['old_tag'], safety: 'sketchy', source: '' })),
    updatePost: vi.fn(async (id, body) => ({ id, ...body })),
    restorePost: vi.fn(async (id) => ({ id, tags: ['restored'], safety: 'unsafe', source: 'https://pixiv.example/1' })),
    gelbooruTagCategories: vi.fn(async () => ({ categories: {} })),
    danbooruNames: vi.fn(async () => ({ renames: {} })),
    createAlias: vi.fn(async () => ({})),
    createPool: vi.fn(async ({ name }) => ({ id: 9, name })),
    addPostsToPool: vi.fn(async () => ({})),
    ...overrides,
  }
}

function notInLibrary() {
  return { lookupNow: vi.fn(async () => null) }
}

// Lets every pending promise chain settle without moving the fake clock.
const settle = () => vi.advanceTimersByTimeAsync(0)

describe('useImportQueue', () => {
  beforeEach(() => {
    vi.useFakeTimers()
  })

  afterEach(() => {
    vi.useRealTimers()
  })

  it('imports in order, one item at a time, and reports each import', async () => {
    const downloads = []
    const api = fakeApi({
      fetchFromUrl: vi.fn(({ url }) => {
        const pending = deferred()
        downloads.push({ url, pending })
        return pending.promise
      }),
    })
    const onImported = vi.fn()
    const queue = useImportQueue({ api, inLibrary: notInLibrary(), onImported })
    queue.enqueue([remotePost('danbooru', 1), remotePost('danbooru', 2)])
    const run = queue.start()
    expect(queue.running.value).toBe(true)
    await settle()

    expect(downloads.map((entry) => entry.url)).toEqual(['https://cdn.danbooru.example/original/1.png'])
    expect(queue.items.map((item) => item.status)).toEqual(['downloading', 'queued'])

    downloads[0].pending.resolve({ token: 'one' })
    await settle()
    expect(queue.items[0]).toMatchObject({ status: 'done', postId: 100, duplicate: false, message: 'Imported · #100' })
    expect(onImported).toHaveBeenCalledWith('danbooru:1', 100, { id: 100 })
    expect(downloads).toHaveLength(1)

    await vi.advanceTimersByTimeAsync(1500)
    expect(downloads).toHaveLength(2)
    downloads[1].pending.resolve({ token: 'two' })
    await run

    expect(onImported).toHaveBeenNthCalledWith(2, 'danbooru:2', 101, { id: 101 })
    expect(queue.running.value).toBe(false)
    expect(queue.progress.value).toEqual({ done: 2, total: 2, failed: 0, skipped: 0 })
  })

  it('looks for a copy in the library a post goes to, and leaves what others added there', async () => {
    const theirs = { id: 50, tags: ['old'], inServerLibrary: true, sharedBy: 'everyone', canEdit: false }
    const api = fakeApi({ getPost: vi.fn(async (id) => (id === 50 ? theirs : { id, tags: ['mine'], sharedBy: null, inServerLibrary: false })) })
    // Both libraries have the first, only your own has the second.
    const copies = { 'danbooru:1': { mine: 7, server: 50 }, 'danbooru:2': { mine: 8 } }
    const lookupNow = async (key, md5, library = 'mine') => {
      const postId = copies[key][library]
      return postId ? { postId } : { postId: copies[key].mine, shared: true }
    }
    const queue = useImportQueue({ api, inLibrary: { lookupNow }, library: () => 'server' })
    queue.options.poolId = 9
    queue.enqueue([remotePost('danbooru', 1), remotePost('danbooru', 2)])
    const run = queue.start()
    await vi.runAllTimersAsync()
    await run

    expect(queue.items[0]).toMatchObject({ status: 'skipped', postId: 50, message: 'Already in the server library · left as it is · #50' })
    expect(api.updatePost).not.toHaveBeenCalled()
    // Having one yourself does not put it in the server library.
    expect(api.createPost.mock.calls.map(([body]) => body.library)).toEqual(['server'])
    expect(api.addPostsToPool).toHaveBeenCalledWith(9, [100])
  })

  it('sends nothing more once it is refused because sharing became a must', async () => {
    const api = fakeApi({ createPost: vi.fn(async () => { throw httpError(403, 'Everyone shares here.', { code: 'must_share' }) }) })
    const queue = useImportQueue({ api, inLibrary: notInLibrary(), library: () => 'mine' })
    queue.enqueue([remotePost('danbooru', 1), remotePost('danbooru', 2)])
    const run = queue.start()
    await vi.runAllTimersAsync()
    await run
    expect(queue.items.map((item) => item.status)).toEqual(['failed', 'cancelled'])
    expect(api.fetchFromUrl).toHaveBeenCalledTimes(1)
  })

  it('merges into the library copy instead of downloading a post already imported', async () => {
    const api = fakeApi()
    const inLibrary = { lookupNow: vi.fn(async (key) => (key === 'danbooru:1' ? { postId: 42 } : null)) }
    const onImported = vi.fn()
    const queue = useImportQueue({ api, inLibrary, onImported })
    const post = remotePost('danbooru', 1, {
      safety: 'unsafe',
      tags: ['1girl', 'miyu_blue_archive'],
      tagCategories: { '1girl': 'general', miyu_blue_archive: 'character' },
      tagDisplayNames: { miyu_blue_archive: 'miyu (blue archive)' },
    })
    queue.enqueue([post])
    await queue.start()

    expect(inLibrary.lookupNow).toHaveBeenCalledWith('danbooru:1', undefined, undefined)
    expect(api.getPost).toHaveBeenCalledWith(42)
    expect(api.fetchFromUrl).not.toHaveBeenCalled()
    expect(api.createPost).not.toHaveBeenCalled()
    // The extension's mergeDuplicate body: library tags first, stricter rating.
    const body = {
      tags: ['old_tag', '1girl', 'miyu_blue_archive', 'danbooru_1'],
      safety: 'unsafe',
      source: 'https://danbooru.example/posts/1',
      tagCategories: { '1girl': 'general', miyu_blue_archive: 'character', danbooru_1: 'meta' },
      tagDisplayNames: { miyu_blue_archive: 'miyu (blue archive)' },
    }
    expect(api.updatePost).toHaveBeenCalledWith(42, body)
    expect(queue.items[0]).toMatchObject({
      status: 'skipped',
      postId: 42,
      message: 'Already in NekoBooru · tags merged · #42',
    })
    expect(onImported).toHaveBeenCalledWith('danbooru:1', 42, { id: 42, ...body })
  })

  it('stamps retryAt when an item starts waiting and clears it when it moves on', async () => {
    vi.setSystemTime(new Date('2026-01-01T00:00:00Z'))
    let calls = 0
    const api = fakeApi({
      fetchFromUrl: vi.fn(async () => {
        calls += 1
        if (calls === 1) throw httpError(400, 'Failed to fetch URL: HTTP 429')
        return { token: 'ok' }
      }),
    })
    const queue = useImportQueue({ api, inLibrary: notInLibrary() })
    queue.enqueue([remotePost('danbooru', 1)])
    expect(queue.items[0].retryAt).toBeNull()
    const run = queue.start()
    await settle()

    expect(queue.items[0]).toMatchObject({ status: 'retrying', retryAt: Date.parse('2026-01-01T00:00:10Z') })
    await vi.advanceTimersByTimeAsync(10000)
    await run
    expect(queue.items[0]).toMatchObject({ status: 'done', retryAt: null })
  })

  it('waits as long as the booru asks when refreshing the post is rate limited', async () => {
    const api = fakeApi()
    const throttled = new RemoteSearchError({ site: 'sankaku', status: 429, kind: 'throttled', retryAfterMs: 120000 })
    const adapters = { sankaku: { refresh: vi.fn().mockRejectedValueOnce(throttled).mockImplementation(async (post) => post) } }
    const queue = useImportQueue({ api, adapters, inLibrary: notInLibrary() })
    queue.enqueue([remotePost('sankaku', 'aB')])
    const run = queue.start()
    await vi.advanceTimersByTimeAsync(119999)
    expect(queue.items[0]).toMatchObject({ status: 'retrying', message: 'Sankaku asked to slow down · retrying in 120 s…' })
    await vi.advanceTimersByTimeAsync(1)
    await run
    expect(queue.items[0].status).toBe('done')
  })

  it('waits and tries again when our own server is busy, and does not blame the booru', async () => {
    const busy = httpError(503, 'The server is busy.', { code: 'server_busy', message: 'The server is busy.', retryAfter: 15 })
    const api = fakeApi({ fetchFromUrl: vi.fn(async () => ({ token: 'ok' })).mockRejectedValueOnce(busy) })
    const queue = useImportQueue({ api, inLibrary: notInLibrary() })
    queue.enqueue([remotePost('danbooru', 1)])
    const run = queue.start()
    await settle()
    expect(queue.items[0]).toMatchObject({ status: 'retrying', message: 'NekoBooru asked to slow down · retrying in 15 s…' })
    await vi.advanceTimersByTimeAsync(15000)
    await run
    expect(queue.items[0].status).toBe('done')
  })

  it('waits 5 s once when the same file is already downloading, then fails', async () => {
    const busy = () => httpError(409, 'This file is already downloading. Wait for that import to finish.')
    let first = true
    const api = fakeApi({
      fetchFromUrl: vi.fn(async ({ url }) => {
        if (url.endsWith('/2.png')) throw busy()
        if (first) {
          first = false
          throw busy()
        }
        return { token: 'ok' }
      }),
    })
    const queue = useImportQueue({ api, inLibrary: notInLibrary() })
    queue.enqueue([remotePost('danbooru', 1), remotePost('danbooru', 2)])
    const run = queue.start()
    await settle()
    expect(queue.items[0].status).toBe('retrying')
    await vi.advanceTimersByTimeAsync(5000)
    expect(queue.items[0].status).toBe('done')
    await vi.advanceTimersByTimeAsync(1500 + 5000)
    await run
    expect(queue.items[1].status).toBe('failed')
    expect(queue.items[1].message).toContain('already downloading')
    expect(api.fetchFromUrl).toHaveBeenCalledTimes(4)
  })

  it('fails an item when post creation fails for another reason', async () => {
    const api = fakeApi({ createPost: vi.fn(async () => { throw httpError(400, 'Unsupported file type') }) })
    const onImported = vi.fn()
    const queue = useImportQueue({ api, inLibrary: notInLibrary(), onImported })
    queue.enqueue([remotePost('danbooru', 1)])
    await queue.start()
    expect(queue.items[0]).toMatchObject({ status: 'failed', message: 'Unsupported file type' })
    expect(onImported).not.toHaveBeenCalled()
  })

  it('posts the 3.7 createPost body with the id tag, extra tags, override and autoTag', async () => {
    const api = fakeApi()
    const queue = useImportQueue({ api, inLibrary: notInLibrary() })
    Object.assign(queue.options, { autoTag: true, extraTags: ['Extra Tag', '1girl', ''], safetyOverride: 'unsafe' })
    const post = remotePost('danbooru', 12370916, {
      tags: ['1girl', 'miyu_blue_archive'],
      tagCategories: { '1girl': 'general', miyu_blue_archive: 'character' },
      tagDisplayNames: { miyu_blue_archive: 'miyu (blue archive)' },
    })
    queue.enqueue([post])
    await queue.start()

    expect(api.fetchFromUrl).toHaveBeenCalledWith({
      url: post.fileUrl,
      referer: 'https://danbooru.example/',
      progressId: expect.any(String),
    })
    expect(api.createPost).toHaveBeenCalledWith({
      contentToken: `tok:${post.fileUrl}`,
      safety: 'unsafe',
      tags: ['1girl', 'miyu_blue_archive', 'extra_tag', 'danbooru_12370916'],
      tagCategories: { '1girl': 'general', miyu_blue_archive: 'character', danbooru_12370916: 'meta' },
      tagDisplayNames: { miyu_blue_archive: 'miyu (blue archive)' },
      source: 'https://danbooru.example/posts/12370916',
      autoTag: true,
      autoTagProfile: 'booru_search',
      tagAfterwards: true,
    }, expect.any(Function))
  })

  it('applies Danbooru spellings to Sankaku and e621 posts and aliases the source spelling', async () => {
    const api = fakeApi({
      danbooruNames: vi.fn(async () => ({
        renames: { 'honoka_(dead_or_alive)': 'honoka_(doa)', 'kasumi_(dead_or_alive)': 'kasumi_(doa)' },
      })),
    })
    const queue = useImportQueue({ api, inLibrary: notInLibrary() })
    const sankaku = remotePost('sankaku', 'zjrmD0QxWaD', {
      tags: ['honoka_dead_or_alive', 'dead_or_alive', '1girl'],
      tagCategories: { honoka_dead_or_alive: 'character', dead_or_alive: 'copyright', '1girl': 'general' },
      tagDisplayNames: { honoka_dead_or_alive: 'honoka (dead or alive)' },
    })
    const e621 = remotePost('e621', 9, {
      tags: ['kasumi_dead_or_alive'],
      tagCategories: { kasumi_dead_or_alive: 'character' },
      tagDisplayNames: { kasumi_dead_or_alive: 'kasumi (dead or alive)' },
    })
    const danbooru = remotePost('danbooru', 3, {
      tags: ['ayane_dead_or_alive'],
      tagCategories: { ayane_dead_or_alive: 'character' },
      tagDisplayNames: { ayane_dead_or_alive: 'ayane (dead or alive)' },
    })
    queue.enqueue([sankaku, e621, danbooru])
    const run = queue.start()
    await vi.advanceTimersByTimeAsync(5000)
    await run

    // One lookup for the whole run, in the booru's own spelling, Danbooru posts excluded.
    expect(api.danbooruNames).toHaveBeenCalledTimes(1)
    expect(api.danbooruNames).toHaveBeenCalledWith(
      ['honoka_(dead_or_alive)', 'dead_or_alive', 'kasumi_(dead_or_alive)'],
      { 'honoka_(dead_or_alive)': 'character', dead_or_alive: 'copyright', 'kasumi_(dead_or_alive)': 'character' },
    )
    expect(api.createPost.mock.calls[0][0]).toMatchObject({
      tags: ['honoka_doa', 'dead_or_alive', '1girl', 'sankaku_zjrmd0qxwad'],
      tagCategories: { honoka_doa: 'character', dead_or_alive: 'copyright', '1girl': 'general', sankaku_zjrmd0qxwad: 'meta' },
    })
    expect(api.createPost.mock.calls[0][0].tagDisplayNames).toEqual({ honoka_doa: 'honoka (doa)' })
    expect(api.createPost.mock.calls[1][0].tags).toEqual(['kasumi_doa', 'e621_9'])
    expect(api.createPost.mock.calls[2][0].tags).toEqual(['ayane_dead_or_alive', 'danbooru_3'])

    expect(api.createAlias).toHaveBeenCalledTimes(2)
    expect(api.createAlias).toHaveBeenNthCalledWith(1, {
      alias: 'honoka_(dead_or_alive)',
      target: 'honoka_(doa)',
      sankakuName: 'honoka_(dead_or_alive)',
    })
    const e621Alias = api.createAlias.mock.calls[1][0]
    expect(e621Alias).toEqual({ alias: 'kasumi_(dead_or_alive)', target: 'kasumi_(doa)' })
    expect(e621Alias).not.toHaveProperty('sankakuName')
  })

  it('imports with the source spelling when the Danbooru lookup or an alias fails', async () => {
    const api = fakeApi({
      danbooruNames: vi.fn(async () => { throw new Error('offline') }),
    })
    const queue = useImportQueue({ api, inLibrary: notInLibrary() })
    queue.enqueue([remotePost('sankaku', 'abc', {
      tags: ['honoka_dead_or_alive'],
      tagCategories: { honoka_dead_or_alive: 'character' },
      tagDisplayNames: { honoka_dead_or_alive: 'honoka (dead or alive)' },
    })])
    await queue.start()
    expect(queue.items[0].status).toBe('done')
    expect(api.createPost.mock.calls[0][0].tags).toEqual(['honoka_dead_or_alive', 'sankaku_abc'])
    expect(api.createAlias).not.toHaveBeenCalled()
  })

  it('fetches Gelbooru categories once per run and keeps general when that fails', async () => {
    const api = fakeApi({
      gelbooruTagCategories: vi.fn(async () => ({
        categories: { templus: 'artist', 'miyu_(blue_archive)': 'character', solo: 'general', azur_lane: 'bogus' },
      })),
    })
    const queue = useImportQueue({ api, inLibrary: notInLibrary() })
    const general = (tags) => Object.fromEntries(tags.map((tag) => [tag, 'general']))
    queue.enqueue([
      remotePost('gelbooru', 1, {
        tags: ['templus', 'solo'],
        tagCategories: general(['templus', 'solo']),
      }),
      remotePost('gelbooru', 2, {
        tags: ['miyu_blue_archive', 'solo', 'azur_lane'],
        tagCategories: general(['miyu_blue_archive', 'solo', 'azur_lane']),
        tagDisplayNames: { miyu_blue_archive: 'miyu (blue archive)' },
      }),
      remotePost('danbooru', 3),
    ])
    const run = queue.start()
    await vi.advanceTimersByTimeAsync(5000)
    await run

    expect(api.gelbooruTagCategories).toHaveBeenCalledTimes(1)
    expect(api.gelbooruTagCategories).toHaveBeenCalledWith(['templus', 'solo', 'miyu_(blue_archive)', 'azur_lane'])
    expect(api.createPost.mock.calls[0][0].tagCategories).toEqual({ templus: 'artist', solo: 'general', gelbooru_1: 'meta' })
    expect(api.createPost.mock.calls[1][0].tagCategories).toEqual({
      miyu_blue_archive: 'character',
      solo: 'general',
      azur_lane: 'general',
      gelbooru_2: 'meta',
    })

    // A second run asks again; a failed lookup leaves the tags general.
    api.gelbooruTagCategories.mockRejectedValueOnce(new Error('HTTP 502'))
    queue.enqueue([remotePost('gelbooru', 4, { tags: ['templus'], tagCategories: { templus: 'general' } })])
    await queue.start()
    expect(api.gelbooruTagCategories).toHaveBeenCalledTimes(2)
    expect(queue.items[3].status).toBe('done')
    expect(api.createPost.mock.calls[3][0].tagCategories).toEqual({ templus: 'general', gelbooru_4: 'meta' })
  })

  it('adds every imported and merged post to the pool once, after the queue drains', async () => {
    const api = fakeApi()
    const inLibrary = { lookupNow: vi.fn(async (key) => (key === 'danbooru:2' ? { postId: 42 } : null)) }
    const queue = useImportQueue({ api, inLibrary })
    queue.options.poolId = 5
    queue.enqueue([
      remotePost('danbooru', 1),
      remotePost('danbooru', 4),
      remotePost('danbooru', 2),
      remotePost('danbooru', 3, { fileUrl: null }),
    ])
    const run = queue.start()
    await settle()
    expect(queue.items[0].status).toBe('done')
    expect(api.addPostsToPool).not.toHaveBeenCalled()
    await vi.advanceTimersByTimeAsync(1500)
    await run

    expect(queue.items.map((item) => item.status)).toEqual(['done', 'done', 'skipped', 'failed'])
    expect(api.addPostsToPool).toHaveBeenCalledTimes(1)
    expect(api.addPostsToPool).toHaveBeenCalledWith(5, [100, 101, 42])
    expect(api.createPool).not.toHaveBeenCalled()
    expect(queue.poolResult.value).toEqual({ poolId: 5, added: 3, error: null })
  })

  it('creates a new pool when asked to', async () => {
    const api = fakeApi()
    const queue = useImportQueue({ api, inLibrary: notInLibrary(), library: () => 'server' })
    Object.assign(queue.options, { poolId: '__new__', newPoolName: '  Cat ears  ' })
    queue.enqueue([remotePost('danbooru', 1)])
    await queue.start()
    expect(api.createPool).toHaveBeenCalledWith({ name: 'Cat ears', library: 'server' })
    expect(api.addPostsToPool).toHaveBeenCalledWith(9, [100])
  })

  it('does not touch pools when nothing was imported', async () => {
    const api = fakeApi({ fetchFromUrl: vi.fn(async () => { throw new Error('Failed to fetch URL: HTTP 404') }) })
    const queue = useImportQueue({ api, inLibrary: notInLibrary() })
    queue.options.poolId = '__new__'
    queue.enqueue([remotePost('danbooru', 1)])
    await queue.start()
    expect(api.createPool).not.toHaveBeenCalled()
    expect(api.addPostsToPool).not.toHaveBeenCalled()
  })

  it('cancel() finishes the current item and cancels the rest', async () => {
    const pending = deferred()
    const api = fakeApi({ fetchFromUrl: vi.fn(() => pending.promise) })
    const onImported = vi.fn()
    const queue = useImportQueue({ api, inLibrary: notInLibrary(), onImported })
    queue.enqueue(['1', '2', '3'].map((id) => remotePost('danbooru', id)))
    const run = queue.start()
    await settle()
    expect(queue.items[0].status).toBe('downloading')

    queue.cancel()
    expect(queue.items.map((item) => item.status)).toEqual(['downloading', 'cancelled', 'cancelled'])
    pending.resolve({ token: 'one' })
    await run

    expect(queue.items.map((item) => item.status)).toEqual(['done', 'cancelled', 'cancelled'])
    expect(api.fetchFromUrl).toHaveBeenCalledTimes(1)
    expect(onImported).toHaveBeenCalledTimes(1)
    expect(queue.running.value).toBe(false)
  })

  it('cancel() during a back-off wait stops the wait at once', async () => {
    const api = fakeApi({ fetchFromUrl: vi.fn(async () => { throw new Error('Failed to fetch URL: HTTP 429') }) })
    const queue = useImportQueue({ api, inLibrary: notInLibrary() })
    queue.enqueue([remotePost('danbooru', 1), remotePost('danbooru', 2)])
    const run = queue.start()
    await settle()
    expect(queue.items[0].status).toBe('retrying')
    queue.cancel()
    await run
    expect(queue.items.map((item) => item.status)).toEqual(['cancelled', 'cancelled'])
    expect(api.fetchFromUrl).toHaveBeenCalledTimes(1)
  })

  it('can import again after a cancel', async () => {
    const api = fakeApi()
    const queue = useImportQueue({ api, inLibrary: notInLibrary() })
    queue.enqueue([remotePost('danbooru', 1)])
    queue.cancel()
    expect(queue.items[0].status).toBe('cancelled')
    queue.enqueue([remotePost('danbooru', 1)])
    expect(queue.items).toHaveLength(1)
    await queue.start()
    expect(queue.items[0].status).toBe('done')
  })

  it('enqueue dedupes by key and marks posts without an original as failed', async () => {
    const queue = useImportQueue({ api: fakeApi(), inLibrary: notInLibrary() })
    const added = queue.enqueue([
      remotePost('danbooru', 1),
      remotePost('danbooru', 1),
      remotePost('sankaku', 'xY', { fileUrl: null, unavailable: 'hidden' }),
      remotePost('e621', 2, { fileUrl: null, unavailable: 'deleted' }),
      { id: 'no-key' },
    ])
    expect(added).toHaveLength(3)
    expect(queue.items.map((item) => [item.key, item.status])).toEqual([
      ['danbooru:1', 'queued'],
      ['sankaku:xY', 'failed'],
      ['e621:2', 'failed'],
    ])
    expect(queue.items[0]).toEqual({
      key: 'danbooru:1',
      post: expect.any(Object),
      status: 'queued',
      message: 'Waiting',
      postId: null,
      duplicate: false,
      attempt: 0,
      retryAt: null,
    })
    expect(queue.items[1].message).toBe('No original file · hidden from logged-out visitors')
    expect(queue.items[2].message).toBe('No original file · deleted on the site')

    queue.enqueue([remotePost('danbooru', 1)])
    expect(queue.items).toHaveLength(3)
    expect(queue.progress.value).toEqual({ done: 0, total: 3, failed: 2, skipped: 0 })

    queue.clearFinished()
    expect(queue.items.map((item) => item.key)).toEqual(['danbooru:1'])
  })

  it('a finished post can be queued again, and start() while running is a no-op', async () => {
    const pending = deferred()
    const api = fakeApi({ fetchFromUrl: vi.fn(() => pending.promise) })
    const inLibrary = { lookupNow: vi.fn(async () => null) }
    const queue = useImportQueue({ api, inLibrary })
    queue.enqueue([remotePost('danbooru', 1)])
    const run = queue.start()
    expect(queue.start()).toBe(run)
    await settle()
    pending.resolve({ token: 't' })
    await run
    expect(api.fetchFromUrl).toHaveBeenCalledTimes(1)

    inLibrary.lookupNow.mockResolvedValueOnce({ postId: 100 })
    queue.enqueue([remotePost('danbooru', 1)])
    expect(queue.items).toHaveLength(1)
    await queue.start()
    expect(queue.items[0]).toMatchObject({ status: 'skipped', postId: 100 })
  })

  it('refreshes each post through its adapter right before downloading', async () => {
    const api = fakeApi()
    const adapters = {
      sankaku: {
        refresh: vi.fn(async (post) => ({ ...post, fileUrl: `https://fresh.example/${post.id}.png?token=new` })),
      },
      danbooru: {
        refresh: vi.fn(async () => { throw Object.assign(new Error('Danbooru hid this original'), { kind: 'unavailable' }) }),
      },
    }
    const queue = useImportQueue({ api, adapters, inLibrary: notInLibrary() })
    queue.enqueue([remotePost('sankaku', 'aB1'), remotePost('danbooru', 2), remotePost('e621', 3)])
    const run = queue.start()
    await vi.advanceTimersByTimeAsync(5000)
    await run

    expect(adapters.sankaku.refresh).toHaveBeenCalledWith(
      expect.objectContaining({ key: 'sankaku:aB1' }),
      { signal: expect.any(AbortSignal), api },
    )
    expect(api.fetchFromUrl.mock.calls[0][0].url).toBe('https://fresh.example/aB1.png?token=new')
    expect(queue.items[1]).toMatchObject({ status: 'failed', message: 'Danbooru hid this original' })
    // No adapter for e621 here: the post is used as it is.
    expect(queue.items[2].status).toBe('done')
    expect(api.fetchFromUrl.mock.calls[1][0].url).toBe('https://cdn.e621.example/original/3.png')
  })

  it('shows download progress while the backend fetches the original', async () => {
    const pending = deferred()
    const api = fakeApi({
      fetchFromUrl: vi.fn(() => pending.promise),
      getFromUrlProgress: vi.fn(async () => ({ received: 12897485, total: 37748736, done: false })),
    })
    const queue = useImportQueue({ api, inLibrary: notInLibrary() })
    queue.enqueue([remotePost('danbooru', 1)])
    const run = queue.start()
    await settle()
    const progressId = api.fetchFromUrl.mock.calls[0][0].progressId
    await vi.advanceTimersByTimeAsync(1000)
    expect(api.getFromUrlProgress).toHaveBeenCalledWith(progressId)
    expect(queue.items[0].message).toBe('Downloading original… 12.3 / 36.0 MB (34%) · 12595 KB/s · 1s')
    await vi.advanceTimersByTimeAsync(1000)
    expect(api.getFromUrlProgress).toHaveBeenCalledTimes(2)
    pending.resolve({ token: 't' })
    await run
    await vi.advanceTimersByTimeAsync(5000)
    expect(api.getFromUrlProgress).toHaveBeenCalledTimes(2)
  })

  it('treats a failed library lookup as not found', async () => {
    const api = fakeApi()
    const inLibrary = { lookupNow: vi.fn(async () => { throw new Error('offline') }) }
    const queue = useImportQueue({ api, inLibrary })
    queue.enqueue([remotePost('danbooru', 1)])
    await queue.start()
    expect(queue.items[0].status).toBe('done')
  })
})
