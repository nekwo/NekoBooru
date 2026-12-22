// Which start of the server answers, or null.
async function runningInstance() {
  try {
    const response = await fetch(`${apiBaseUrl()}/health`, { cache: 'no-store' })
    const body = await response.json()
    return response.ok && body.status === 'ok' ? body.instance || 'unknown' : null
  } catch {
    return null
  }
}

// A restart is through when another start of the server answers: the old one,
// named by the answer to the restart request, keeps answering while the new one loads.
export async function waitForRestart(previousInstance) {
  for (let attempt = 0; attempt < 480; attempt += 1) {
    await delay(250)
    const instance = await runningInstance()
    if (instance && instance !== previousInstance) return
  }
  throw new Error('the new copy did not start. If NekoBooru still works, the old one is still running')
}

function apiBaseUrl() {
  const configured = import.meta.env.VITE_API_URL
  if (configured) return configured.replace(/\/$/, '')
  return `${window.location.protocol}//${window.location.host}/api`
}

function delay(ms) {
  return new Promise((resolve) => setTimeout(resolve, ms))
}
