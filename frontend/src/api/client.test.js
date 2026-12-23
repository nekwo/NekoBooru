import { afterEach, describe, expect, it, vi } from 'vitest'

import api from './index.js'
import { ApiError } from './request.js'

afterEach(() => {
  vi.unstubAllGlobals()
})

describe('API request errors', () => {
  async function failure(fetchImpl, call = () => api.getPosts()) {
    vi.stubGlobal('fetch', vi.fn(fetchImpl))
    try {
      await call()
    } catch (error) {
      return error
    }
    throw new Error('the request did not fail')
  }

  function errorResponse(status, body, headers = {}) {
    return {
      ok: false,
      status,
      headers: new Headers(headers),
      json: vi.fn().mockResolvedValue(body),
    }
  }

  it('types an HTTP error and reads Retry-After from the response header', async () => {
    const detail = { code: 'upstream_throttled', message: 'slow down' }
    const error = await failure(async () => errorResponse(429, { detail }, { 'Retry-After': '12' }))
    expect(error).toBeInstanceOf(ApiError)
    expect(error).toMatchObject({ kind: 'http', status: 429, detail, retryAfterMs: 12000, message: 'slow down' })
  })

  it("falls back to the relay detail's retryAfter seconds", async () => {
    const error = await failure(async () => errorResponse(503, { detail: { code: 'upstream_throttled', retryAfter: 30 } }))
    expect(error).toMatchObject({ kind: 'http', status: 503, retryAfterMs: 30000 })
    const plain = await failure(async () => errorResponse(500, { detail: 'boom' }))
    expect(plain).toMatchObject({ kind: 'http', status: 500, retryAfterMs: null, message: 'boom' })
  })

  it('types any fetch TypeError as a network failure, whatever the browser calls it', async () => {
    const error = await failure(async () => { throw new TypeError('Load failed') })
    expect(error).toBeInstanceOf(ApiError)
    expect(error).toMatchObject({ kind: 'network', status: null, retryAfterMs: null })
    expect(error.message).toContain('Backend server is not running')
  })

  it('types an abort and keeps the AbortError name callers check', async () => {
    const error = await failure(async () => { throw new DOMException('The operation was aborted.', 'AbortError') })
    expect(error).toBeInstanceOf(ApiError)
    expect(error).toMatchObject({ kind: 'aborted', name: 'AbortError', status: null })
  })
})

function successfulResponse(payload = {}) {
  return {
    ok: true,
    json: vi.fn().mockResolvedValue(payload),
  }
}

describe('API request headers', () => {
  it('keeps JSON content type when an idempotency header is supplied', async () => {
    const fetchMock = vi.fn().mockResolvedValue(successfulResponse({ id: 'job-1' }))
    vi.stubGlobal('fetch', fetchMock)

    await api.createUploadJob({
      kind: 'local',
      filename: 'tomoko.gif',
      size: 10_000_000,
      mimeType: 'image/gif',
    }, 'request-1')

    expect(fetchMock).toHaveBeenCalledWith('/api/upload-jobs', expect.objectContaining({
      method: 'POST',
      headers: {
        'Content-Type': 'application/json',
        'Idempotency-Key': 'request-1',
      },
    }))

    await api.publishUploadJob('job-1', {
      artifactId: 'artifact-1',
      revision: 1,
      tags: [],
      safety: 'safe',
    }, 'request-2')

    expect(fetchMock).toHaveBeenLastCalledWith('/api/upload-jobs/job-1/publish', expect.objectContaining({
      method: 'POST',
      headers: {
        'Content-Type': 'application/json',
        'Idempotency-Key': 'request-2',
      },
    }))
  })

  it('lets the browser set multipart boundaries for file uploads', async () => {
    const fetchMock = vi.fn().mockResolvedValue(successfulResponse({ token: 'upload-1' }))
    vi.stubGlobal('fetch', fetchMock)
    const file = new File(['GIF89a'], 'tiny.gif', { type: 'image/gif' })

    await api.uploadFile(file)

    const [, config] = fetchMock.mock.calls[0]
    expect(config.body).toBeInstanceOf(FormData)
    expect(config.headers).not.toHaveProperty('Content-Type')
  })

  it('waits for the job that saves a large file, and fails as a quick save does', async () => {
    vi.useFakeTimers()
    const later = (last) => {
      const jobs = [{ status: 'publishing', overallProgress: 30 }, null, last]
      return vi.fn(async (url, { body } = {}) => {
        if (url === '/api/posts') return successfulResponse(JSON.parse(body).mayAnswerLater ? { job: { id: 'j1' } } : {})
        if (url === '/api/posts/7') return successfulResponse({ id: 7, tags: ['a'] })
        const job = jobs.shift()
        return job ? successfulResponse(job) : { ok: false, status: 524, json: async () => ({}) }
      })
    }
    const seen = []
    vi.stubGlobal('fetch', later({ status: 'completed', resultPostId: 7, metrics: { tagging: 'waiting' } }))
    const saved = api.createPost({ contentToken: 'tok' }, (percent) => seen.push(percent))
    await vi.advanceTimersByTimeAsync(10_000)
    expect(await saved).toEqual({ id: 7, tags: ['a'], tagging: 'waiting' })
    expect(seen).toEqual([30])

    vi.stubGlobal('window', new EventTarget())
    vi.stubGlobal('fetch', later({ status: 'failed', error: { code: 'duplicate_post', message: 'x', postId: 7, deleted: false } }))
    const known = api.createPost({ contentToken: 'tok' }).catch((error) => error)
    await vi.advanceTimersByTimeAsync(10_000)
    expect(await known).toMatchObject({ status: 409, detail: { code: 'duplicate_post', postId: 7, post: { id: 7 } } })
    vi.useRealTimers()
  })

  it('asks again for a file that the server takes long to fetch, and fails as a quick answer does', async () => {
    vi.useFakeTimers()
    vi.stubGlobal('window', new EventTarget())
    const later = (last) => {
      const answers = [{ done: false }, null, last]
      return vi.fn(async (url, { body } = {}) => {
        if (url === '/api/uploads/from-url') return successfulResponse(JSON.parse(body).mayAnswerLater ? { import: { id: 'i1' } } : {})
        const answer = url === '/api/uploads/imports/i1' && answers.shift()
        return answer ? successfulResponse(answer) : { ok: false, status: 524, json: async () => ({}) }
      })
    }
    vi.stubGlobal('fetch', later({ done: true, answer: { token: 'tok' } }))
    const fetched = api.fetchFromUrl({ url: 'https://a.test/a.png' })
    await vi.advanceTimersByTimeAsync(10_000)
    expect(await fetched).toEqual({ token: 'tok' })

    const detail = { code: 'server_busy', message: 'Busy.', retryAfter: 15 }
    vi.stubGlobal('fetch', later({ done: true, refusal: { status: 503, detail } }))
    const busy = api.fetchFromUrl({ url: 'https://a.test/a.png' }).catch((error) => error)
    await vi.advanceTimersByTimeAsync(10_000)
    expect(await busy).toMatchObject({ status: 503, detail, retryAfterMs: 15_000 })
    vi.useRealTimers()
  })

  it('says in words what the server refuses, and that the account has changed', async () => {
    const changed = vi.fn()
    vi.stubGlobal('window', new EventTarget())
    window.addEventListener('neko:rights-changed', changed)
    const refuse = (code) => vi.stubGlobal('fetch', vi.fn(async () => ({
      ok: false, status: 403, json: async () => ({ detail: { code, message: 'server text' } }),
    })))
    refuse('storage_limit_reached')
    await expect(api.createPost({})).rejects.toThrow('Your space on this server is full.')
    expect(changed).not.toHaveBeenCalled()
    refuse('must_share')
    await expect(api.createPost({})).rejects.toThrow('On this server, everyone shares what they add.')
    expect(changed).toHaveBeenCalledTimes(1)
    refuse('something_else')
    await expect(api.createPost({})).rejects.toThrow('server text')
  })
})
