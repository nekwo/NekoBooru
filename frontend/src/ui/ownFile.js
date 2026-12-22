// Pictures can come from another address than the server's own (an image CDN).
// Showing them works from anywhere, but a script may only read what this server
// sends itself. Whatever is saved, copied, converted or drawn asks here.

export function isElsewhere(url) {
  try {
    return new URL(url, window.location.origin).origin !== window.location.origin
  } catch {
    return false
  }
}

// Where this server itself keeps the file of a post.
export function ownFileUrl({ contentUrl, sha256, extension }) {
  if (!sha256 || !isElsewhere(contentUrl)) return contentUrl
  return `/api/media/posts/${sha256.slice(0, 2)}/${sha256}${extension}`
}
