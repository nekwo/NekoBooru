const assert = require('node:assert/strict')
const ig = require('./instagram-user.js')

// Run with: node browser-extension/shared/instagram-user.test.js
// Who an Instagram upload belongs to, for its instagram_user_<name> tag.

assert.equal(ig.instagramUsernameFromUrl('https://www.instagram.com/rrruri.cos/'), 'rrruri.cos')
assert.equal(ig.instagramUsernameFromUrl('https://www.instagram.com/rrruri.cos/p/DAbc123/'), 'rrruri.cos')
assert.equal(ig.instagramUsernameFromUrl('https://www.instagram.com/Rrruri.Cos/reel/DAbc123/?img_index=2'), 'rrruri.cos')
assert.equal(ig.instagramUsernameFromUrl('https://www.instagram.com/stories/rrruri.cos/3500000000/'), 'rrruri.cos')
// A bare post or a site page names nobody.
assert.equal(ig.instagramUsernameFromUrl('https://www.instagram.com/p/DAbc123/'), '')
assert.equal(ig.instagramUsernameFromUrl('https://www.instagram.com/explore/tags/cosplay/'), '')
assert.equal(ig.instagramUsernameFromUrl('https://www.instagram.com/'), '')
assert.equal(ig.instagramUsernameFromUrl('https://x.com/rrruri/'), '')
assert.equal(ig.instagramUsernameFromUrl('not a url'), '')

assert.equal(ig.instagramUserTag('rrruri.cos'), 'instagram_user_rrruri_cos')
assert.equal(ig.instagramUserTag('_under_'), 'instagram_user_under')
assert.equal(ig.instagramUserTag(''), '')

// A minimal stand-in for the DOM walk: each node has its own links and a parent.
function node(tagName, { links = [], parent = null, box = false } = {}) {
  return {
    tagName,
    parentElement: parent,
    querySelectorAll: () => links.map((href) => ({ getAttribute: () => href })),
    matches: () => box,
  }
}

const page = 'https://www.instagram.com/'
const body = node('BODY', { links: ['/someone_else/'] })
const feed = node('MAIN', { links: ['/someone_else/', '/rrruri.cos/'], parent: body, box: true })
const article = node('ARTICLE', { links: ['/explore/', '/rrruri.cos/', '/p/DAbc123/'], parent: feed, box: true })
const photo = node('DIV', { parent: article })
assert.equal(ig.instagramUsernameFromElement(photo, page), 'rrruri.cos')

// Outside any post the walk stops at the post box instead of reaching the sidebar.
const loose = node('DIV', { parent: node('ARTICLE', { links: ['/p/DAbc123/'], parent: body, box: true }) })
assert.equal(ig.instagramUsernameFromElement(loose, page), '')
// Other sites never ask.
assert.equal(ig.instagramUsernameFromElement(photo, 'https://x.com/home'), '')

console.log('instagram-user tests passed')
