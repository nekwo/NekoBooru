const assert = require('node:assert/strict')
const urls = require('./media-urls.js')

// Run with: node browser-extension/shared/media-urls.test.js
// Exercised against a real tweet: x.com/BlueWaifu/status/2095853665160425960
// carries three animated GIFs, and X numbers them /photo/1../photo/3 even
// though each one is served as an mp4.

const TWEET = 'https://x.com/BlueWaifu/status/2095853665160425960'
const OTHER = 'https://x.com/someone/status/111'

// --- attachment index ------------------------------------------------------
// The second attachment must not read as the first.
assert.equal(urls.xMediaIndexFromUrl(`${TWEET}/photo/2`), 1)
assert.equal(urls.xMediaIndexFromUrl(`${TWEET}/photo/1`), 0)
// X uses /video/<n> for real videos and /photo/<n> for GIFs; both are indexes.
assert.equal(urls.xMediaIndexFromUrl(`${TWEET}/video/2`), 1)
assert.equal(urls.xMediaIndexFromUrl('https://twitter.com/a/status/1/photo/3'), 2)
// No attachment in the URL means the index is unknown, not zero.
for (const none of [TWEET, 'https://x.com/BlueWaifu', 'https://example.com/status/1/photo/2', '']) {
  assert.equal(urls.xMediaIndexFromUrl(none), null, none)
}

// --- carrying the index across a status URL --------------------------------
// A status URL read off the page is always bare; the address bar restores it.
assert.equal(urls.withXMediaIndexPath(TWEET, `${TWEET}/photo/2`), `${TWEET}/photo/2`)
assert.equal(urls.withXMediaIndexPath(TWEET, `${TWEET}/video/3`), `${TWEET}/video/3`)
// An index the URL already carries wins over the address bar.
assert.equal(urls.withXMediaIndexPath(`${TWEET}/photo/3`, `${TWEET}/photo/2`), `${TWEET}/photo/3`)
// A different tweet (a quoted post, a reply) must not borrow this page's index.
assert.equal(urls.withXMediaIndexPath(OTHER, `${TWEET}/photo/2`), OTHER)
assert.equal(urls.withXMediaIndexPath(TWEET, TWEET), TWEET)
assert.equal(urls.withXMediaIndexPath('', `${TWEET}/photo/2`), '')

// --- the account -----------------------------------------------------------
assert.equal(urls.tweetUsernameFromUrl(`${TWEET}/photo/2`), 'BlueWaifu')
// x.com/i/status/<id> is X's own path, not an account called "i".
assert.equal(urls.tweetUsernameFromUrl('https://x.com/i/status/111'), '')

// --- what counts as directly fetchable X media -----------------------------
assert.equal(urls.isTwitterCdnMediaUrl('https://video.twimg.com/tweet_video/HRX3ytfWwAEJz21.mp4'), true)
assert.equal(urls.isTwitterCdnMediaUrl('https://pbs.twimg.com/media/Gx1?format=jpg&name=orig'), true)
// A real X video is an MSE blob, and an avatar is not tweet media.
assert.equal(urls.isTwitterCdnMediaUrl('blob:https://x.com/abc-123'), false)
assert.equal(urls.isTwitterCdnMediaUrl('https://pbs.twimg.com/profile_images/1/a.jpg'), false)
assert.equal(urls.isTwitterCdnMediaUrl('https://example.com/a.mp4'), false)

// --- pbs originals ---------------------------------------------------------
// name=orig answers only in the upload's own format. X's 2026 layout shows
// every photo as webp, and webp+orig is a 404, so a webp URL asks for the
// full-size 4096x4096 variant instead (valid in any format).
const PHOTO = 'https://pbs.twimg.com/media/HXBBHZzX0AAOQAK'
for (const [raw, expected] of [
  [`${PHOTO}?format=webp&name=large`, `${PHOTO}?format=webp&name=4096x4096`],
  [`${PHOTO}?format=jpg&name=small`, `${PHOTO}?format=jpg&name=orig`],
  [`${PHOTO}?format=png&name=900x900`, `${PHOTO}?format=png&name=orig`],
  [`${PHOTO}.jpg`, `${PHOTO}.jpg?format=jpg&name=orig`],
]) {
  assert.equal(urls.normalizeUploadSrcUrl(raw), expected, raw)
}
// The page's webp and the API capture's .jpg original are one photo.
assert.equal(urls.pbsMediaKey(`${PHOTO}?format=webp&name=large`), urls.pbsMediaKey(`${PHOTO}.jpg?format=jpg&name=orig`))
assert.notEqual(urls.pbsMediaKey(`${PHOTO}?format=webp`), urls.pbsMediaKey('https://pbs.twimg.com/media/HXBDoi5WwAAQUmY?format=webp'))

console.log('media-urls tests passed')
