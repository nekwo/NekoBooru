import { isElsewhere } from './ownFile.js'

const ASK_AGAIN_AFTER_MS = 5 * 60_000

// Links to an image CDN run out. A page that was open for longer asks the server
// again, which brings new ones; not over and over, should the CDN be down.
// Returns what to call with the address of a picture that did not load.
export function useFreshLinks(ask) {
  let askedAt = -Infinity
  return (url) => {
    if (!isElsewhere(url) || performance.now() - askedAt < ASK_AGAIN_AFTER_MS) return
    askedAt = performance.now()
    ask()
  }
}
