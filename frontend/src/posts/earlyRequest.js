// The first request of the page being opened, sent while its code still
// downloads and the sign-in is still being checked. The page then takes the
// answer instead of asking again. Anything but a good, recent answer to exactly
// its request is dropped, and the page asks for itself as it always did.
const MAX_AGE_MS = 10000
let early = null

export function startEarlyRequest(url) {
  early = {
    url,
    startedAt: Date.now(),
    answer: fetch(url, { credentials: 'include' })
      .then((response) => (response.ok ? response.json() : null))
      .catch(() => null),
  }
}

// The answer (null when it is of no use), once, for whoever asks first.
export async function takeEarlyAnswer(url) {
  const taken = early
  early = null
  if (!taken || taken.url !== url || Date.now() - taken.startedAt > MAX_AGE_MS) return null
  return taken.answer
}
