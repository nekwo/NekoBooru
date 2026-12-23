const ASK_EVERY_MS = 250
// The server itself gives a new copy two minutes to load. One from before it said `restarting` never tells that it gave up.
const LOADS_WITHIN_MS = 150_000
const BACK_WITHIN_MS = 10 * 60_000

// What the page can tell by who answers: the old copy, or nobody. `afterLong` replaces the text after so many milliseconds.
const STAGES = {
  loading: {
    text: 'NekoBooru is loading again in the background. You can keep using it until that is done.',
    long: 15_000,
    afterLong: 'NekoBooru is still loading in the background. After an update this can take longer, because the database is copied before it is changed. You can keep using NekoBooru until that is done.',
    limit: LOADS_WITHIN_MS,
    failed: 'NekoBooru could not be loaded again, so it goes on without a restart. Its log may say why.',
  },
  away: {
    text: 'NekoBooru is changing over and does not answer for a moment.',
    long: 5_000,
    afterLong: 'NekoBooru does not answer yet. After an update this can take several minutes, because the database is copied before it is changed. Leave it running.',
    limit: BACK_WITHIN_MS,
    failed: 'NekoBooru has not answered for 10 minutes. Start it by hand. Its log may say what went wrong.',
  },
}

// Resolves when another start of the server answers: the old one, named by the
// answer to the restart request, keeps answering while the new one loads.
// `say` is given a sentence for the person who waits, each time it changes.
export async function waitForRestart(previousInstance, say = () => {}) {
  let stage = null
  let since = 0
  let said = ''
  for (;;) {
    await new Promise((resolve) => setTimeout(resolve, ASK_EVERY_MS))
    const answer = await health()
    if (answer && answer.instance !== previousInstance) return
    if (answer?.restarting === false) throw new Error(STAGES.loading.failed)

    const now = answer ? STAGES.loading : STAGES.away
    if (now !== stage) [stage, since] = [now, Date.now()]
    const waited = Date.now() - since
    if (waited > stage.limit) throw new Error(stage.failed)
    const text = waited > stage.long ? stage.afterLong : stage.text
    if (text !== said) say(said = text)
  }
}

// What the server that answers says about itself, or null.
async function health() {
  try {
    const response = await fetch(`${apiBaseUrl()}/health`, { cache: 'no-store', signal: AbortSignal.timeout(5000) })
    const body = await response.json()
    return response.ok && body.status === 'ok' ? body : null
  } catch {
    return null
  }
}

function apiBaseUrl() {
  const configured = import.meta.env.VITE_API_URL
  if (configured) return configured.replace(/\/$/, '')
  return `${window.location.protocol}//${window.location.host}/api`
}
