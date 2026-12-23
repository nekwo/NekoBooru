// What somebody did in a dialog that opened with `before` and ended with `after`, as the
// server takes it: tags that came to the post or went from it meanwhile are left as they are.
export function tagChanges(before, after) {
  return {
    addTags: after.filter((tag) => !before.includes(tag)),
    removeTags: before.filter((tag) => !after.includes(tag)),
  }
}
