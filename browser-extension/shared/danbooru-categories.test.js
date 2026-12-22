const assert = require('node:assert/strict')
const categories = require('./danbooru-categories.js')

// Run with: node browser-extension/shared/danbooru-categories.test.js
// Every Danbooru response here is a fake; nothing touches the network. Batches,
// caching, throttling and the category map are the shared cases in
// danbooru-categories.fixture.test.js.

function fakeDanbooru(known = {}) {
  const calls = []
  const fetch = async (url, init) => {
    calls.push({ url: new URL(url), init })
    const names = new URL(url).searchParams.get('search[name_comma]').split(',')
    const rows = names.filter((name) => name in known).map((name) => ({ name, category: known[name] }))
    return { ok: true, status: 200, json: async () => rows }
  }
  return { fetch, calls }
}

function safebooruJob(tags, tagCategories = {}) {
  return {
    kind: 'safebooru',
    postId: '55',
    groupTag: 'safebooru_55',
    media: [{ tags: [...tags, 'safebooru_55'], tagCategories: { ...tagCategories, safebooru_55: 'meta' } }],
  }
}

async function main() {
  // Failures leave the tags out (they stay general) and never throw.
  {
    const failing = async () => { throw new TypeError('Failed to fetch') }
    assert.deepEqual(await categories.resolveDanbooruCategories(['templus'], { fetch: failing, storage: null }), {})
    const hanging = (input, { signal }) => new Promise((_, reject) => signal.addEventListener('abort', () => reject(new Error('aborted'))))
    assert.deepEqual(await categories.resolveDanbooruCategories(['templus'], { fetch: hanging, storage: null, timeoutMs: 10 }), {})
  }

  // A Safebooru job: general tags take Danbooru's category, the page's own
  // categories and the id tag stay, a failure leaves the job untouched.
  {
    const danbooru = fakeDanbooru({ templus: 1, 'miyu_(blue_archive)': 4, blue_archive: 3, safebooru_55: 0 })
    const job = safebooruJob(['templus', 'miyu_(blue_archive)', 'blue_archive', 'solo'], { blue_archive: 'artist' })
    await categories.applyDanbooruCategories(job, { fetch: danbooru.fetch, storage: null })
    assert.deepEqual(job.media[0].tagCategories, {
      templus: 'artist',
      'miyu_(blue_archive)': 'character',
      blue_archive: 'artist',
      solo: 'general',
      safebooru_55: 'meta',
    })
    // The browser's own Danbooru login is used.
    assert.equal(danbooru.calls[0].init.credentials, 'include')
    assert.deepEqual(danbooru.calls[0].url.searchParams.get('search[name_comma]').split(','), ['templus', 'miyu_(blue_archive)', 'solo'])

    const failed = safebooruJob(['templus'])
    await categories.applyDanbooruCategories(failed, { fetch: async () => { throw new Error('offline') }, storage: null })
    assert.deepEqual(failed.media[0].tagCategories, { safebooru_55: 'meta' })
  }

  // Only Safebooru jobs are looked up.
  {
    const danbooru = fakeDanbooru({ templus: 1 })
    const job = { kind: 'gelbooru', groupTag: 'gelbooru_1', media: [{ tags: ['templus'], tagCategories: {} }] }
    await categories.applyDanbooruCategories(job, { fetch: danbooru.fetch, storage: null })
    assert.equal(danbooru.calls.length, 0)
    assert.deepEqual(job.media[0].tagCategories, {})
  }

  console.log('danbooru-categories tests passed')
}

main().catch((error) => {
  console.error(error)
  process.exitCode = 1
})
