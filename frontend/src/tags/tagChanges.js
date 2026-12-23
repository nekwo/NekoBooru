// `current` with what somebody did in a dialog that opened with `before` and ended
// with `after`: what they added is added, what they took off is taken off. Tags that
// came to the post meanwhile stay, and tags that went stay away.
export function withTagChanges(current, before, after) {
  const removed = new Set(before.filter((tag) => !after.includes(tag)))
  const added = after.filter((tag) => !before.includes(tag))
  return [...new Set([...current.filter((tag) => !removed.has(tag)), ...added])]
}
