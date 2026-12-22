// Whether you may change a post, as the server says: somebody else's shared
// library is only to look at. A server too old to say leaves everything open,
// and refuses by itself what it always refused.
export function mayEdit(post) {
  return post?.canEdit !== false
}
