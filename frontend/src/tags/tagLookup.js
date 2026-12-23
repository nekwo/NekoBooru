const LIST_LENGTH = 10 // What the server suggests at most; a full list has no room for more.

/**
 * Suggestions for the word somebody is typing, for one text field.
 * `autocomplete` is the tags store's. Only the latest word is ever answered.
 */
export function createTagLookup(autocomplete) {
  let turn = 0
  let answered = null

  // The library answers in a few ms and a booru may take seconds, so `show(rows, { first, done })`
  // gets the library's tags at once and, with options.includeRemote, the filled-up list later.
  // Its first rows are the same ones, so a highlighted row stays where it is.
  async function look(word, options, show) {
    cancel()
    const mine = turn
    const own = await autocomplete(word, { ...options, includeRemote: false })
    if (mine !== turn) return
    answered = word
    const done = !options.includeRemote || own.length >= LIST_LENGTH
    show(own, { first: true, done })
    if (done) return
    const filledUp = await autocomplete(word, options)
    if (mine === turn) show(filledUp.length > own.length ? filledUp : own, { first: false, done: true })
  }

  // The word is gone or another one: an answer still on its way is not shown.
  function cancel() {
    turn += 1
    answered = null
  }

  return { look, cancel, isFor: (word) => answered === word }
}

// The booru's post count, abbreviated so it cannot pass for a count of the library's posts.
export function booruCount(tag) {
  const value = Number(tag.remoteCount) || 0
  if (value >= 1000000) return `${tag.source} ${(value / 1000000).toFixed(1)}M`
  if (value >= 1000) return `${tag.source} ${(value / 1000).toFixed(1)}k`
  return `${tag.source} ${value}`
}
