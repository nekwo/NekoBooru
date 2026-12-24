// The one tag lookup behind a tag box, for the extension and the web app
// (frontend/src/tags/tagLookup.js): the library's tags at once, the boorus' among them later.
//
// Loaded as a plain script before tag-suggestions.js, and by a side-effect import in the
// web app. No DOM or chrome.*.
;(function installTagLookup(root) {
  /**
   * Suggestions for the word somebody is typing, for one text field.
   * `store` is the tags store. Only the latest word is ever answered.
   */
  function createTagLookup(store) {
    let turn = 0
    let answered = null
    // What the boorus suggested last. Rows that fit the next letters too stay in the list meanwhile.
    let fromBoorus = []

    // The library answers in a few ms and a booru may take seconds, so `show(rows, { first, done, unanswered })`
    // gets the library's tags at once and, with `boorus`, the list with theirs among them later.
    async function look(word, { boorus, ...options }, show) {
      cancel()
      const mine = turn
      const own = await store.autocomplete(word, options)
      if (mine !== turn) return
      answered = word
      show(boorus ? withFitting(own, fromBoorus, word) : own, { first: true, done: !boorus, unanswered: [] })
      if (!boorus) return
      const { tags, unanswered } = await store.autocompleteWithBoorus(word, options)
      if (mine !== turn) return
      const remote = tags.filter((tag) => tag.remote)
      // None may also mean that no booru was asked, or that none answered.
      if (remote.length) fromBoorus = remote
      show(remote.length ? tags : withFitting(tags.length ? tags : own, fromBoorus, word), { first: false, done: true, unanswered })
    }

    // The word is gone or another one: an answer still on its way is not shown.
    function cancel() {
      turn += 1
      answered = null
    }

    return { look, cancel, isFor: (word) => answered === word }
  }

  const NO_MATCH = 5

  // How well a stored name fits the typed one, 0 the best: match_rank() in backend/app/core/tag_names.py.
  function matchRank(name, typed) {
    if (name === typed) return 0
    if (name.startsWith(`${typed}_`)) return 1
    if (name.endsWith(`_${typed}`)) return 2
    if (name.includes(`_${typed}_`)) return 3
    return name.startsWith(typed) ? 4 : NO_MATCH
  }

  // The library's rows with those of the boorus among them that fit `word`, in the server's order.
  function withFitting(own, remote, word) {
    const typed = word.toLowerCase().replace(/[^\p{L}\p{N}_:.-]+/gu, '_').replace(/_+/g, '_').replace(/^_|_$/g, '')
    const fitting = remote.filter((tag) => matchRank(tag.name, typed) < NO_MATCH && !own.some((one) => one.name === tag.name))
    if (!typed || !fitting.length) return own
    return [...own, ...fitting].sort((a, b) => matchRank(a.name, typed) - matchRank(b.name, typed))
  }

  /** The rows that came later, with those down to the chosen one left where they are, under the pointer. */
  function keepChosen(shown, chosen, rows) {
    const kept = shown.slice(0, chosen + 1)
    return [...kept, ...rows.filter((tag) => !kept.some((one) => one.name === tag.name))]
  }

  root.NekoBooruTagLookup = { createTagLookup, keepChosen }
})(globalThis)
