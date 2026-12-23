// Asking the user's instance for something from one of the extension's pages: the
// JSON it answers, or an error that says in words why it refused. Sending it a file,
// which waits for a busy server and takes a large file in pieces, or having it fetch one
// itself. And having it make a post of that.
;(function installServerRequests(root) {
  const rules = root.NekoBooruImportRules
  // The size of the server's pieces. A file no larger goes in one request.
  const PIECE_BYTES = 16 * 1024 * 1024
  // The waits after a piece did not get through; one that does starts them anew.
  const RECONNECT_MS = [2000, 5000, 15000, 30000, 60000]
  // Between two questions how far saving a large file, or fetching one, has come.
  const LOOK_AGAIN_MS = 1500

  // `detail` is what the server's refusals carry: a sentence, or an object with a code.
  function explain(detail) {
    if (!detail || typeof detail === 'string') return detail || ''
    const refusal = root.NekoBooruServerLibrary.refusalText(detail)
    if (refusal) return refusal
    const parts = []
    if (detail.message) parts.push(detail.message)
    if (detail.host) parts.push(`host: ${detail.host}`)
    if (detail.path) parts.push(`path: ${detail.path}`)
    if (detail.ytDlpVersion) parts.push(`yt-dlp: ${detail.ytDlpVersion}`)
    if (detail.hint) parts.push(detail.hint)
    if (!parts.length) return JSON.stringify(detail)
    return parts.join(' · ')
  }

  // `json` is sent as the body. The error of a refused request has `status`, `detail`
  // and `retryAfterMs`, which NekoBooruImportRules.throttleDelayMs goes by; without a
  // `status` the server was not reached.
  async function ask(url, { json, ...options } = {}) {
    if (json !== undefined) {
      options = { ...options, headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(json) }
    }
    const response = await NekoAuth.authFetch(url, options)
    const answer = await response.json().catch(() => ({}))
    if (response.ok) return answer
    throw refused(response.status, answer.detail || `HTTP ${response.status}`, response.headers.get('Retry-After'))
  }

  function refused(status, detail, retryAfter) {
    const seconds = Number(retryAfter || detail.retryAfter)
    return Object.assign(new Error(explain(detail)), { detail, status, retryAfterMs: seconds > 0 ? seconds * 1000 : null })
  }

  const pause = (ms) => new Promise((resolve) => setTimeout(resolve, ms))

  // `ask` until the server has a slot free, waiting as long as it says; `say` gets
  // the words for each wait.
  async function askPatiently(url, options, say = () => {}) {
    for (let attempt = 0; ; attempt += 1) {
      try {
        return await ask(url, options)
      } catch (error) {
        const delay = error.detail?.code === 'server_busy' ? rules.throttleDelayMs(error, attempt) : null
        if (delay === null) throw error
        say(rules.slowDownText(rules.throttledBy(error), delay))
        await pause(delay)
      }
    }
  }

  // Sends a file and returns its content token.
  async function sendFile(instanceUrl, blob, filename, say = () => {}) {
    const uploads = `${instanceUrl}/api/uploads`
    const inPieces = blob.size > PIECE_BYTES ? await sendPieces(`${uploads}/pieces`, blob, filename, say) : null
    if (inPieces) return inPieces
    const body = new FormData()
    body.append('content', blob, filename)
    say('Sending the file…')
    return tokenOf(await askPatiently(uploads, { method: 'POST', body }, say))
  }

  function tokenOf(answer) {
    if (!answer.token) throw new Error('no upload token returned')
    return answer.token
  }

  // null: the server is from before pieces.
  async function sendPieces(pieces, blob, name, say) {
    let started
    try {
      started = await askPatiently(pieces, { method: 'POST', json: { name, size: blob.size } }, say)
    } catch (error) {
      if (error.status === 404 || error.status === 405) return null
      throw error
    }
    const upload = `${pieces}/${encodeURIComponent(started.id)}`
    // What is left of an unfinished upload takes room on the server for a day.
    const token = await NekoAuth.getApiToken()
    const drop = () => fetch(upload, {
      method: 'DELETE', keepalive: true, headers: token ? { Authorization: `Bearer ${token}` } : {},
    }).catch(() => {})
    root.addEventListener('pagehide', drop)
    try {
      let received = Number(started.received) || 0
      while (received < blob.size) {
        say(`Sending the file… ${Math.floor((received * 100) / blob.size)}%`)
        const piece = blob.slice(received, received + (Number(started.pieceSize) || PIECE_BYTES))
        received = await keepTrying(say, async (again) => {
          // How much arrived is the server's to say: a piece can be cut off half way.
          const from = again ? Number((await ask(upload)).received) : received
          if (from !== received) return from
          const now = Number((await askPatiently(`${upload}?offset=${from}`, { method: 'PUT', body: piece }, say)).received)
          if (!(now > from)) throw new Error('The server did not take the file.')
          return now
        })
      }
      say('The server is checking the file…')
      return tokenOf(await keepTrying(say, () => askPatiently(`${upload}/finish`, { method: 'POST' }, say)))
    } catch (error) {
      drop()
      throw error
    } finally {
      root.removeEventListener('pagehide', drop)
    }
  }

  // A lost connection, a proxy's time-out or a piece out of step passes; a refusal does not.
  function mayPass({ status, detail }) {
    return !status || status === 408 || detail?.code === 'wrong_offset' || [500, 502, 503, 504].includes(status) || status > 519
  }

  async function keepTrying(say, run) {
    for (let attempt = 0; ; attempt += 1) {
      try {
        return await run(attempt > 0)
      } catch (error) {
        const delay = RECONNECT_MS[attempt]
        if (!delay || !mayPass(error)) throw error
        say(`Lost the connection to NekoBooru · going on in ${delay / 1000} s…`)
        await pause(delay)
      }
    }
  }

  // Has the server fetch a file: `from` is its address for that, such as from-url. Returns
  // what that answers, `token` among it. A slow one goes on by itself and is asked about; an
  // older server knows nothing of it and answers when it is done.
  async function fetchFile(instanceUrl, from, body, say = () => {}) {
    const uploads = `${instanceUrl}/api/uploads`
    const answer = await ask(`${uploads}/${from}`, { method: 'POST', json: { ...body, mayAnswerLater: true } })
    if (!answer.import) return answer
    for (;;) {
      await pause(LOOK_AGAIN_MS)
      const now = await keepTrying(say, () => ask(`${uploads}/imports/${encodeURIComponent(answer.import.id)}`))
      if (now.refusal) throw refused(now.refusal.status, now.refusal.detail)
      if (now.done) return now.answer
    }
  }

  // Has the server make a post of an upload: returns the post, or fails as POST /api/posts
  // does. A large file is saved by a job, however long that takes; an older server knows
  // nothing of it and answers with the post right away, as every server does for a small file.
  async function savePost(instanceUrl, body, say = () => {}) {
    const posts = `${instanceUrl}/api/posts`
    const answer = await askPatiently(posts, { method: 'POST', json: { ...body, mayAnswerLater: true } }, say)
    if (!answer.job) return answer
    const askPost = (id) => keepTrying(say, () => ask(`${posts}/${id}`))
    for (;;) {
      await pause(LOOK_AGAIN_MS)
      const job = await keepTrying(say, () => ask(`${instanceUrl}/api/upload-jobs/${encodeURIComponent(answer.job.id)}`))
      if (job.status === 'completed') return { ...await askPost(job.resultPostId), ...job.metrics }
      if (job.status !== 'publishing') {
        const detail = job.error || { message: job.message }
        if (detail.postId && !detail.deleted) detail.post = await askPost(detail.postId)
        throw Object.assign(new Error(explain(detail)), { detail, status: detail.code === 'duplicate_post' ? 409 : 400 })
      }
      say(`Saving post… ${job.overallProgress}%`)
    }
  }

  root.NekoBooruServer = { ask, askPatiently, fetchFile, savePost, sendFile }
})(globalThis)
