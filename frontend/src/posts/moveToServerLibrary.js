import { api } from '../api'

// Why the server left a post where it was.
const REASONS = {
  already_there: 'already there',
  not_found: 'not yours, or deleted',
  file_blocked: 'blocked by an admin',
  deleted_by_admin: 'deleted there by an admin, who can restore it',
  file_refused: 'the file could not be prepared',
  server_library_closed: 'you may not add there any more',
  storage_limit_reached: 'no room left in the storage limit',
  failed: 'something went wrong',
}

const posts = (count) => `${count} post${count === 1 ? '' : 's'}`

export function moveQuestion(count) {
  const [these, they] = count === 1 ? ['this post', 'it leaves'] : [`${count} posts`, 'they leave']
  return `Move ${these} to the server library? Everyone on this server will see ${count === 1 ? 'it' : 'them'}, and ${they} your own library and its pools. Notes and comments go along.`
}

// Moves your own posts to the server library. Returns the ids that went, and what
// happened in words.
export async function moveToServerLibrary(ids) {
  const { skipped = [] } = await api.movePostsToServerLibrary(ids)
  const left = new Set(skipped.map(({ postId }) => postId))
  const movedIds = ids.filter((id) => !left.has(id))
  const counts = new Map()
  for (const { reason } of skipped) {
    const why = REASONS[reason] || String(reason || 'not possible').replaceAll('_', ' ')
    counts.set(why, (counts.get(why) || 0) + 1)
  }
  const reasons = [...counts].map(([why, count]) => (skipped.length === 1 ? why : `${count} ${why}`)).join(', ')
  const parts = []
  if (movedIds.length || !skipped.length) parts.push(`${posts(movedIds.length)} moved to the server library.`)
  if (skipped.length) parts.push(`${posts(skipped.length)} not moved: ${reasons}.`)
  return { movedIds, text: parts.join(' ') }
}
