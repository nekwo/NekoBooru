// Waiting for the server to come back after a restart it was asked for.
export async function waitForBackendAfterRestart() {
  const base = apiBaseUrl()
  let sawOffline = false
  for (let attempt = 0; attempt < 80; attempt += 1) {
    await delay(750)
    try {
      const response = await fetch(`${base}/health`, { cache: 'no-store' })
      if (response.ok) {
        const body = await response.json().catch(() => ({}))
        if (body.status === 'ok' && (sawOffline || attempt > 4)) return
      }
    } catch {
      sawOffline = true
    }
  }
  throw new Error('backend did not respond after restart')
}

function apiBaseUrl() {
  const configured = import.meta.env.VITE_API_URL
  if (configured) return configured.replace(/\/$/, '')
  return `${window.location.protocol}//${window.location.host}/api`
}

function delay(ms) {
  return new Promise((resolve) => setTimeout(resolve, ms))
}
