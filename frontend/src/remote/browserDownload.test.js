import { describe, expect, it, vi } from 'vitest'

import { danbooruAdapter } from './adapters/danbooru.js'
import { browserDownload } from './browserDownload.js'
import { useImportQueue } from './useImportQueue'

function fileResponse(bytes, type = 'image/png', status = 200) {
  return new Response(status === 200 ? new Uint8Array(bytes) : null, {
    status,
    headers: { 'content-type': type, 'content-length': String(bytes.length) },
  })
}

describe('browserDownload', () => {
  it('returns the original as a File named after its URL, without cookies', async () => {
    const fetch = vi.fn(async () => fileResponse([1, 2, 3]))
    const progress = []
    const file = await browserDownload('https://cdn.donmai.us/original/1a/fe/abc.png', { fetch, onProgress: (p) => progress.push(p) })
    expect(fetch.mock.calls[0][1]).toMatchObject({ credentials: 'omit' })
    expect(file.name).toBe('abc.png')
    expect(file.type).toBe('image/png')
    expect(file.size).toBe(3)
    expect(progress.at(-1)).toEqual({ received: 3, total: 3 })
  })

  it('reports an HTTP failure in the backend /from-url wording', async () => {
    const fetch = vi.fn(async () => fileResponse([], 'text/html', 429))
    await expect(browserDownload('https://cdn.donmai.us/x.png', { fetch })).rejects.toMatchObject({
      message: 'Failed to fetch URL: HTTP 429',
      upstreamStatus: 429,
    })
  })
})

describe('import queue with a browser-downloading adapter', () => {
  function post() {
    return {
      key: 'danbooru:1', site: 'danbooru', id: '1', fileUrl: 'https://cdn.donmai.us/original/1a/fe/abc.png',
      fileExt: 'png', mediaType: 'image', safety: 'safe', tags: ['1girl'], tagCategories: { '1girl': 'general' },
      tagDisplayNames: {}, source: null, unavailable: null, referer: 'https://danbooru.donmai.us/',
    }
  }

  function api() {
    return {
      fetchFromUrl: vi.fn(async () => ({ token: 'backend' })),
      getFromUrlProgress: vi.fn(async () => ({ received: 0, total: 0 })),
      uploadFile: vi.fn(async () => ({ token: 'browser' })),
      createPost: vi.fn(async () => ({ id: 7 })),
      danbooruNames: vi.fn(async () => ({ renames: {} })),
      createAlias: vi.fn(async () => ({})),
    }
  }

  const inLibrary = { lookupNow: vi.fn(async () => null) }

  it('uploads the bytes the browser downloaded instead of asking the backend to fetch', async () => {
    const client = api()
    const file = new File([new Uint8Array([1])], 'abc.png', { type: 'image/png' })
    const adapters = { danbooru: { refresh: async (p) => p, download: vi.fn(async () => file) } }
    const queue = useImportQueue({ api: client, adapters, inLibrary })
    queue.enqueue([post()])
    await queue.start()
    expect(adapters.danbooru.download).toHaveBeenCalledTimes(1)
    expect(client.uploadFile).toHaveBeenCalledWith(file)
    expect(client.fetchFromUrl).not.toHaveBeenCalled()
    expect(client.createPost.mock.calls[0][0]).toMatchObject({ contentToken: 'browser' })
  })

  it('falls back to the backend when the browser cannot reach the file at all', async () => {
    const client = api()
    const adapters = { danbooru: { refresh: async (p) => p, download: vi.fn(async () => { throw new TypeError('Failed to fetch') }) } }
    const queue = useImportQueue({ api: client, adapters, inLibrary })
    queue.enqueue([post()])
    await queue.start()
    expect(client.uploadFile).not.toHaveBeenCalled()
    expect(client.fetchFromUrl).toHaveBeenCalledTimes(1)
    expect(client.createPost.mock.calls[0][0]).toMatchObject({ contentToken: 'backend' })
  })

  it('is what the Danbooru adapter does', () => {
    expect(typeof danbooruAdapter.download).toBe('function')
  })
})
