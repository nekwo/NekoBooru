// The adapters are only downloaded once a booru is asked for something: most
// visits, and every visit of a user who may not browse boorus, never do.
let registry = null
let failedAddress = null

async function download() {
  try {
    if (!failedAddress) return await import('./registry.js')
    return await import(/* @vite-ignore */ `${failedAddress}?again=${Date.now()}`)
  } catch (error) {
    // Chromium answers a second import of an address that failed once with the
    // same failure, until the page is reloaded. Its message names the address.
    const [address] = String(error?.message).match(/https?:\/\/[^\s?]+\.js/) || []
    if (address?.startsWith(`${window.location.origin}/`)) failedAddress = address
    throw new Error('The booru search code could not be downloaded. Try again, or reload the page.', { cause: error })
  }
}

// One download however many ask; after a failed one, the next to ask tries again.
function loadRegistry() {
  registry ||= download().catch((error) => {
    registry = null
    throw error
  })
  return registry
}

// A function from a site to its adapter, for who has to know it at once later on.
export async function loadAdapterFor() {
  return (await loadRegistry()).adapterFor
}

// One site's adapter; null for a site we do not search.
export async function loadAdapter(site) {
  return (await loadRegistry()).adapterFor(site)
}
