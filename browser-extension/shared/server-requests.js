// Asking the user's instance for something from one of the extension's pages: the
// JSON it answers, or an error that says in words why it refused.
;(function installServerRequests(root) {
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
    const detail = answer.detail || `HTTP ${response.status}`
    const seconds = Number(response.headers.get('Retry-After') || detail.retryAfter)
    throw Object.assign(new Error(explain(detail)), {
      detail, status: response.status, retryAfterMs: seconds > 0 ? seconds * 1000 : null,
    })
  }

  root.NekoBooruServer = { ask }
})(globalThis)
