// @vitest-environment jsdom
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { uploadsApi } from './uploads.js'

const MB = 1024 * 1024

// Keeps what arrives, as the server does; `trouble` says what goes wrong with the next pieces.
function pretendServer() {
  const server = { uploads: {}, begun: 0, trouble: [], offsets: [], asked: [] }
  const answer = (status, body) => ({ ok: status < 300, status, headers: { get: () => null }, json: async () => body })
  vi.stubGlobal('fetch', vi.fn(async (url, { method = 'GET', body } = {}) => {
    server.asked.push(`${method} ${url}`)
    if (url.includes('/upload-jobs/')) return server.job(url)
    const [, id, finish] = url.match(/\/uploads\/pieces\/?([^/]*)(\/finish)?$/)
    if (!id) {
      server.begun += 1
      const made = `u${server.begun}`
      server.uploads[made] = { size: JSON.parse(body).size, received: 0 }
      return answer(200, { id: made, pieceSize: 16 * MB, received: 0 })
    }
    const upload = server.uploads[id]
    if (!upload) return answer(404, { detail: { code: 'upload_not_found', message: 'Start it again.' } })
    if (method === 'DELETE') delete server.uploads[id]
    if (finish) return answer(200, { token: id })
    return answer(200, { id, pieceSize: 16 * MB, received: upload.received })
  }))
  vi.stubGlobal('XMLHttpRequest', class {
    upload = {}
    open(method, url) { this.url = url }
    setRequestHeader() {}
    getResponseHeader() { return null }
    abort() { this.onabort(); this.onloadend() }
    async send(blob) {
      const [, id, offset] = this.url.match(/pieces\/(.*)\?offset=(\d+)/)
      const upload = server.uploads[id]
      server.offsets.push(Number(offset) / MB)
      const trouble = server.trouble.shift()
      await Promise.resolve()
      if (trouble === 'hangs') return
      if (trouble?.arrived !== undefined) {
        upload.received += trouble.arrived
        this.onerror()
      } else {
        const right = Number(offset) === upload.received
        if (right) upload.received += blob.size
        this.status = right ? 200 : 409
        this.responseText = JSON.stringify(right ? { received: upload.received } : { detail: { code: 'wrong_offset', received: upload.received } })
        this.onload()
      }
      this.onloadend()
    }
  })
  return server
}

const bigFile = () => new File([new Uint8Array(40 * MB)], 'long.mp4', { type: 'video/mp4', lastModified: 5 })

describe('uploading a large file', () => {
  let server
  beforeEach(() => {
    vi.useFakeTimers()
    localStorage.clear()
    server = pretendServer()
  })
  afterEach(() => {
    vi.useRealTimers()
    vi.unstubAllGlobals()
  })

  it('goes on where a broken connection stopped, and says that it waits', async () => {
    server.trouble = [undefined, { arrived: 4 * MB }]
    const seen = []
    const done = uploadsApi.uploadFile(bigFile(), { onProgress: (sent) => seen.push(sent / MB), onWaiting: (waits) => seen.push(waits) })
    await vi.advanceTimersByTimeAsync(5000)
    expect(await done).toEqual({ token: 'u1' })
    expect(server.offsets).toEqual([0, 16, 20, 36])
    expect(seen.filter((one) => one === true)).toHaveLength(1)
    expect(seen.filter(Number).at(-1)).toBe(40)
  })

  it('goes on after a reload when the same file is chosen again, and starts anew when the server forgot it', async () => {
    server.trouble = [undefined, 'hangs']
    uploadsApi.uploadFile(bigFile())
    await vi.advanceTimersByTimeAsync(0)
    expect(server.offsets).toEqual([0, 16])

    const again = uploadsApi.uploadFile(bigFile())
    await vi.advanceTimersByTimeAsync(0)
    expect(await again).toEqual({ token: 'u1' })
    expect(server.offsets).toEqual([0, 16, 16, 32])

    server.trouble = ['hangs']
    uploadsApi.uploadFile(bigFile())
    await vi.advanceTimersByTimeAsync(0)
    server.uploads = {}
    expect(await uploadsApi.uploadFile(bigFile())).toEqual({ token: 'u3' })
  })

  it('waits for a job that has the file when a proxy did not wait for its answer', async () => {
    const answer = (status, body) => ({ ok: status < 300, status, json: async () => body })
    const said = [{ status: 'uploading' }, { status: 'uploading' }, { status: 'content_ready' }]
    server.job = (url) => (url.endsWith('/content-from') ? answer(524, {}) : answer(200, said.shift()))
    const done = uploadsApi.uploadJobContent('j1', bigFile())
    await vi.advanceTimersByTimeAsync(5000)
    expect(await done).toEqual({ status: 'content_ready' })
    expect(server.asked.filter((one) => one.endsWith('/content-from'))).toHaveLength(1)

    server.job = (url) => (url.endsWith('/content-from') ? answer(524, {})
      : answer(200, { status: 'failed', error: { code: 'unsupported_file_type', message: 'This is no video.' } }))
    await expect(uploadsApi.uploadJobContentFrom('j2', 'tok')).rejects.toThrow('This is no video.')
  })

  it('is given up here and on the server when it is cancelled', async () => {
    server.trouble = ['hangs']
    const cancel = new AbortController()
    const upload = uploadsApi.uploadFile(bigFile(), { signal: cancel.signal }).catch((error) => error)
    await vi.advanceTimersByTimeAsync(0)
    cancel.abort()
    expect((await upload).kind).toBe('aborted')
    await vi.advanceTimersByTimeAsync(0)
    expect(server.asked.at(-1)).toBe('DELETE /api/uploads/pieces/u1')
    expect(localStorage.getItem('nekobooru.uploadsUnderWay')).toBe('{}')
  })
})
