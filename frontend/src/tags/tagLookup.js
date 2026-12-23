/**
 * Suggestions for the word somebody is typing, for one text field.
 * `store` is the tags store. Only the latest word is ever answered.
 */
export function createTagLookup(store) {
  let turn = 0
  let answered = null

  // The library answers in a few ms and a booru may take seconds, so `show(rows, { first, done, unanswered })`
  // gets the library's tags at once and, with `boorus`, the list with theirs among them later.
  async function look(word, { boorus, ...options }, show) {
    cancel()
    const mine = turn
    const own = await store.autocomplete(word, options)
    if (mine !== turn) return
    answered = word
    show(own, { first: true, done: !boorus, unanswered: [] })
    if (!boorus) return
    const { tags, unanswered } = await store.autocompleteWithBoorus(word, options)
    if (mine === turn) show(tags.length ? tags : own, { first: false, done: true, unanswered })
  }

  // The word is gone or another one: an answer still on its way is not shown.
  function cancel() {
    turn += 1
    answered = null
  }

  return { look, cancel, isFor: (word) => answered === word }
}

/** The rows that came later, with those down to the chosen one left where they are, under the pointer. */
export function keepChosen(shown, chosen, rows) {
  const kept = shown.slice(0, chosen + 1)
  return [...kept, ...rows.filter((tag) => !kept.some((one) => one.name === tag.name))]
}

// The booru's post count, abbreviated so it cannot pass for a count of the library's posts.
export function booruCount(tag) {
  const value = Number(tag.remoteCount) || 0
  if (value >= 1000000) return `${tag.source} ${(value / 1000000).toFixed(1)}M`
  if (value >= 1000) return `${tag.source} ${(value / 1000).toFixed(1)}k`
  return `${tag.source} ${value}`
}
