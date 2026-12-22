// Whose a post or pool is, in a few words; '' when it is just your own.
// `serverLibrary` is the one of /api/auth/me: a pool only says whose it is.
export function ownerLabel(item, serverLibrary = null) {
  if (item?.inServerLibrary || (item?.sharedBy && item.sharedBy === serverLibrary?.name)) return 'Server library'
  return item?.sharedBy ? `Shared by ${item.sharedBy}` : ''
}

// Who put a post in the server library; '' when that was the library's own account.
export function adderLabel(post, username = '') {
  if (!post?.inServerLibrary || !post.addedBy) return ''
  return `added by ${post.addedBy === username ? 'you' : post.addedBy}`
}
