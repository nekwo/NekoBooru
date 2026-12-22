const assert = require('node:assert/strict')
const fs = require('node:fs')
const path = require('node:path')
const vm = require('node:vm')

// Run with: node browser-extension/capture/x-media.test.js
// X attachment resolution, exercised against a real tweet:
// x.com/BlueWaifu/status/2095853665160425960 carries three animated GIFs, and
// X numbers them /photo/1../photo/3 even though each one is served as an mp4.
// That combination is what used to make every "download /photo/2" hand back
// the tweet's first attachment, so the fixtures below mirror it exactly.

// The scripts are plain ones sharing a global scope: load them the way the
// browser does, with the globals their context would have.
function load(files, globals) {
  const context = vm.createContext({ URL, setTimeout, console, ...globals })
  for (const file of files) {
    vm.runInContext(fs.readFileSync(path.join(__dirname, file), 'utf8'), context, { filename: file })
  }
  return context
}

const storage = { get: async () => ({}), set: async () => {} }
const worker = load(['../shared/media-urls.js', 'x-media-cache.js'], {
  chrome: { storage: { local: storage } },
  xMediaCache: new Map(),
  X_MEDIA_CACHE_KEY: 'cache',
  X_MEDIA_CACHE_MAX_AGE_MS: 60 * 60 * 1000,
})

const TWEET = 'https://x.com/BlueWaifu/status/2095853665160425960'
const OTHER = 'https://x.com/someone/status/111'
const GIF = [
  'https://video.twimg.com/tweet_video/HRX3yxWbAAAKy0_.mp4',
  'https://video.twimg.com/tweet_video/HRX3ytfWwAEJz21.mp4',
  'https://video.twimg.com/tweet_video/HRX3yt8aIAAcKgH.mp4',
]

// What the worker hands out for a tweet after caching these entries.
const cached = (tweetId, ...batches) => {
  for (const media of batches) worker.cacheXMedia([{ tweetId, media }])
  return Array.from(worker.getXMedia(tweetId), ({ url, index }) => [url, index])
}

async function main() {
  // --- the click itself identifies a GIF -----------------------------------
  // Right-clicking the second GIF gives its own mp4, so no lookup is needed.
  const clicked = worker.xAttachmentFromClick({ mediaType: 'video', srcUrl: GIF[1] })
  assert.equal(clicked?.url, GIF[1])
  assert.equal(clicked?.type, 'video')
  // A real video's src is a blob the server cannot fetch - leave it to yt-dlp.
  assert.equal(worker.xAttachmentFromClick({ mediaType: 'video', srcUrl: 'blob:https://x.com/abc' }), null)
  // A still counts when nothing was playing under the pointer, so the reader
  // can right-click a specific slide even while the URL names another.
  const PHOTO3 = 'https://pbs.twimg.com/media/Gx3?format=jpg&name=orig'
  const still = worker.xAttachmentFromClick({ mediaType: 'image', srcUrl: PHOTO3 }, false)
  assert.equal(still?.url, PHOTO3)
  assert.equal(still?.type, 'image')
  // Over a player the same <img> is only the poster frame.
  assert.equal(worker.xAttachmentFromClick({ mediaType: 'image', srcUrl: PHOTO3 }, true), null)
  // A GIF's poster is not on the /media/ path at all.
  assert.equal(
    worker.xAttachmentFromClick({
      mediaType: 'image',
      srcUrl: 'https://pbs.twimg.com/tweet_video_thumb/HRX3ytfWwAEJz21.jpg',
    }, false),
    null,
  )

  // --- a page scrape must not relabel an attachment ------------------------
  // A click on a page whose URL does not say which attachment it is records a
  // null index. Merged into the cache, that entry must lose the dedupe to the
  // indexed copy rather than moving GIF 2 into position 0.
  const inOrder = GIF.map((url, index) => ({ type: 'video', url, index }))
  assert.deepEqual(
    cached('2095853665160425960', [{ type: 'video', url: GIF[1], index: null }], inOrder),
    GIF.map((url, index) => [url, index]),
  )
  // Media known only from the page still survives, just ordered last.
  assert.deepEqual(
    cached('222', [{ type: 'video', url: GIF[1], index: null }, { type: 'video', url: GIF[0], index: 0 }]),
    [[GIF[0], 0], [GIF[1], null]],
  )
  // The page's webp and the API capture's .jpg original are one photo.
  assert.deepEqual(cached('333', [
    { type: 'image', url: 'https://pbs.twimg.com/media/HXBBHZzX0AAOQAK?format=webp&name=large', index: null },
    { type: 'image', url: 'https://pbs.twimg.com/media/HXBBHZzX0AAOQAK.jpg', index: 0 },
  ]).map(([, index]) => index), [0])

  // --- the captured tweet payload keeps X's own ordering -------------------
  const attachment = async (url) => (await worker.capturedXAttachment(url))?.url ?? null
  assert.equal(await attachment(`${TWEET}/photo/2`), GIF[1])
  assert.equal(await attachment(`${TWEET}/photo/1`), GIF[0])
  assert.equal(await attachment(`${TWEET}/photo/3`), GIF[2])
  // Without an index in the URL there is nothing to resolve - do not guess.
  assert.equal(await attachment(TWEET), null)
  assert.equal(await attachment(`${OTHER}/photo/2`), null)
  // An index past the end must not wrap round to the first attachment.
  assert.equal(await attachment(`${TWEET}/photo/9`), null)

  // --- the post under a right-click ----------------------------------------
  // A post's first status link in the 2026 layout is its /photo/1 media link;
  // the post itself is the bare status. That link is always bare otherwise, so
  // the lightbox's index has to come from the page the reader is on.
  const link = { getAttribute: () => '/BlueWaifu/status/2095853665160425960/photo/1', querySelector: () => null }
  const article = { querySelectorAll: () => [link] }
  link.closest = () => article
  const statusUrlOn = (href) => load(['../shared/media-urls.js', 'track-cursor-x.js'], {
    location: { origin: 'https://x.com', hostname: 'x.com', href },
  }).statusUrlFromStack([{ closest: () => article }])
  assert.equal(statusUrlOn('https://x.com/home'), TWEET)
  assert.equal(statusUrlOn(`${TWEET}/photo/2`), `${TWEET}/photo/2`)

  // --- which X responses get captured --------------------------------------
  // The matcher lives inside an IIFE, so read the literal out of the source.
  const captureSource = fs.readFileSync(path.join(__dirname, 'x-media-capture.js'), 'utf8')
  const literal = captureSource.match(/const CAPTURE_ENDPOINT = (\/.*\/)\n/)?.[1]
  assert.ok(literal, 'CAPTURE_ENDPOINT literal not found')
  const capture = new RegExp(literal.slice(1, -1))

  for (const captured of [
    '/i/api/graphql/aBc123/TweetDetail',
    '/graphql/aBc123/TweetDetail',
    // The old allow-list named fourteen operations; these are the kind of
    // rename or addition that used to fall through silently.
    '/i/api/graphql/aBc123/TweetDetailWithVisibilityResults',
    '/i/api/graphql/aBc123/NotificationsTimeline',
    '/i/api/graphql/aBc123/ConversationTimeline',
    // Direct messages come over REST, not GraphQL, so they never matched.
    '/i/api/1.1/dm/conversation/1569552145-2468.json',
    '/i/api/1.1/dm/inbox_initial_state.json',
    '/i/api/1.1/dm/user_updates.json',
    '/1.1/dm/conversation/1569552145-2468.json',
  ]) {
    assert.equal(capture.test(captured), true, captured)
  }

  for (const ignored of [
    '/i/api/1.1/jot/client_event.json',
    '/i/api/2/notifications/all.json',
    '/i/api/graphql/aBc123/TweetDetail/extra',
    '/home',
    '/BlueWaifu/status/2095853665160425960/photo/2',
  ]) {
    assert.equal(capture.test(ignored), false, ignored)
  }

  // --- which video playlists get captured ----------------------------------
  const playlistLiteral = captureSource.match(/const PLAYLIST_PATH = (\/.*\/)\n/)?.[1]
  assert.ok(playlistLiteral, 'PLAYLIST_PATH literal not found')
  const playlist = new RegExp(playlistLiteral.slice(1, -1))

  // The master playlist, which names the media id yt-dlp needs.
  assert.equal(playlist.exec('/amplify_video/2128163032077410305/pl/0gAmYjbS2eaOdWsW.m3u8')?.[1], '2128163032077410305')
  assert.equal(playlist.exec('/ext_tw_video/1939869904997388288/pu/pl/GCjba_1bgUQXpEIP.m3u8')?.[1], '1939869904997388288')
  for (const ignored of [
    // One quality or the audio alone: yt-dlp needs the master to pair them.
    '/amplify_video/2128163032077410305/pl/avc1/720x720/5_rct2M6TUzaQRMB.m3u8',
    '/amplify_video/2128163032077410305/pl/mp4a/128000/FHJYSf5yOs3nnvGC.m3u8',
    '/amplify_video/2128163032077410305/vid/avc1/0/0/720x720/seg.m4s',
    '/tweet_video/abc.mp4',
  ]) {
    assert.equal(playlist.test(ignored), false, ignored)
  }

  console.log('x-media tests passed')
}

main().catch((error) => {
  console.error(error)
  process.exitCode = 1
})
