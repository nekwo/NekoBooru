// Whether you may change a post or a pool, as the server says: somebody else's
// shared library is only to look at. A server too old to say leaves everything
// open, and refuses by itself what it always refused.
export function mayEdit(item) {
  return item?.canEdit !== false
}

// Whether a post and a pool are in one library: a pool holds only posts of its own.
export function sameLibrary(one, other) {
  return (one?.sharedBy || null) === (other?.sharedBy || null)
}
