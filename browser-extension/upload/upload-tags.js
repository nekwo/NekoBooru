// Upload popup: the tag box - pills, autocomplete, and the categories and
// display names that travel with the submitted tags.
//
// Plain script sharing upload.html's global scope; loaded before upload.js.

// The categories for the tags actually being submitted.
function pickTagCategories(submittedTags) {
  const picked = {}
  ;(submittedTags || []).forEach((tag) => {
    const category = knownTagCategories[tag]
    if (category && category !== 'general') picked[tag] = category
  })
  return picked
}

// NekoBooru flattens "miyu_(blue_archive)" to "miyu_blue_archive", so pass the
// qualifier spelling along as the display name and the sidebar can show
// "miyu (blue archive)" the way the source booru did.
function pickTagDisplayNames(submittedTags) {
  const picked = {}
  ;(submittedTags || []).forEach((tag) => {
    if (knownTagDisplayNames[tag]) picked[tag] = knownTagDisplayNames[tag]
    else if (knownTagCategories[tag] && tag.includes('(')) picked[tag] = tag.replace(/_/g, ' ')
  })
  return picked
}

// ---------------------------------------------------------------------------
// Tags: confirmed tags become solid pills (mirrors the web UI's TagInput), the
// text input only ever holds the tag currently being typed. Autocomplete
// queries that single in-progress word.
// ---------------------------------------------------------------------------

let debounceTimer = null
let tags = []
const tagSuggestions = NekoBooruTagSuggestions.attach(document.getElementById('suggestions'), pickSuggestion)

function setupTagAutocomplete() {
  els.tags.addEventListener('input', onTagInput)
  els.tags.addEventListener('keydown', onTagKeydown)
  els.tags.addEventListener('blur', () => {
    // Delay so a click on a suggestion still registers
    setTimeout(() => {
      tagSuggestions.hide()
      commitInput()
    }, 150)
  })
}

// Normalise a raw tag the way the web UI does: lowercase, spaces -> underscores.
function normalizeTag(raw) {
  return raw.trim().toLowerCase().replace(/\s+/g, '_')
}

function addTags(raw) {
  let added = false
  for (const part of raw.split(',')) {
    const tag = normalizeTag(part)
    if (tag && !tags.includes(tag)) {
      tags.push(tag)
      added = true
    }
  }
  if (added) renderPills()
}

// Turn whatever is currently in the input into pill(s).
function commitInput() {
  if (!els.tags.value.trim()) return
  addTags(els.tags.value)
  els.tags.value = ''
  tagSuggestions.hide()
}

function renderPills() {
  els.tagPills.innerHTML = ''
  tags.forEach((tag) => {
    const pill = document.createElement('span')
    pill.className = 'tag'
    pill.textContent = tag
    const remove = document.createElement('button')
    remove.className = 'remove-tag'
    remove.type = 'button'
    remove.innerHTML = '&times;'
    remove.setAttribute('aria-label', `Remove ${tag}`)
    remove.addEventListener('click', () => removeTag(tag))
    pill.appendChild(remove)
    els.tagPills.appendChild(pill)
  })
}

function setTags(nextTags) {
  tags = [...new Set((nextTags || []).map(normalizeTag).filter(Boolean))]
  renderPills()
}

function removeTag(tag) {
  tags = tags.filter((t) => t !== tag)
  renderPills()
  els.tags.focus()
}

// Bumped per lookup, so a slow answer for an older word cannot replace a newer one.
let suggestSeq = 0

function onTagInput() {
  // A comma finalises every tag before it, keeping only the trailing fragment.
  if (els.tags.value.includes(',')) {
    const parts = els.tags.value.split(',')
    const remainder = parts.pop()
    addTags(parts.join(','))
    els.tags.value = remainder
  }

  clearTimeout(debounceTimer)
  const word = els.tags.value.trim()
  const seq = ++suggestSeq
  if (!word) {
    tagSuggestions.hide()
    return
  }
  debounceTimer = setTimeout(async () => {
    try {
      // Your own tags first: they answer in a few ms, while the booru top-up
      // can take seconds. The boorus are only asked when few local tags match.
      const url = `${instanceUrl}/api/tags/autocomplete?q=${encodeURIComponent(word)}`
      const res = await NekoAuth.authFetch(url)
      if (!res.ok || seq !== suggestSeq) return
      const local = await res.json()
      if (seq !== suggestSeq) return
      tagSuggestions.show(local)
      if (local.length >= 10) return
      const remoteRes = await NekoAuth.authFetch(`${url}&includeRemote=true`)
      if (!remoteRes.ok || seq !== suggestSeq) return
      const merged = await remoteRes.json()
      // The server keeps local rows first, so a highlighted row stays put.
      if (seq !== suggestSeq || merged.length <= local.length) return
      tagSuggestions.show(merged, { keepSelected: true })
    } catch {
      if (seq === suggestSeq) tagSuggestions.hide()
    }
    // Long enough that a normal typing run costs a request per pause rather
    // than per keystroke - these queries can reach public boorus, which is not
    // a budget to spend one character at a time.
  }, 300)
}

function pickSuggestion(tag) {
  // A remote tag brings its category with it; the library has never seen it,
  // so this is the only chance to file it as a character rather than general.
  if (tag.remote && tag.name) {
    knownTagCategories[tag.name] = tag.category || 'general'
    if (tag.displayName && tag.displayName !== tag.name) knownTagDisplayNames[tag.name] = tag.displayName
  }
  // Suggestion names come from the server already normalised.
  if (!tags.includes(tag.name)) {
    tags.push(tag.name)
    renderPills()
  }
  els.tags.value = ''
  tagSuggestions.hide()
  els.tags.focus()
}

function onTagKeydown(e) {
  // Backspace on an empty input removes the last pill.
  if (e.key === 'Backspace' && !els.tags.value && tags.length) {
    e.preventDefault()
    removeTag(tags[tags.length - 1])
    return
  }

  if (tagSuggestions.handleKey(e) || e.key !== 'Enter') return
  e.preventDefault()
  commitInput()
}

// ---------------------------------------------------------------------------
// Upload
// ---------------------------------------------------------------------------

function parseTags() {
  // Fold any half-typed tag still sitting in the input into the pill list.
  commitInput()
  const tweetTag = twitterPostTag()
  if (els.includeTweetTag.checked && tweetTag && !tags.includes(tweetTag)) {
    tags.push(tweetTag)
  }
  const booruTag = booruPostTag()
  if (els.includeTweetTag.checked && booruTag && !tags.includes(booruTag)) {
    tags.push(booruTag)
  }
  const usernameTag = uploaderUsernameTag()
  if (els.includeTweetUsername.checked && usernameTag && !tags.includes(usernameTag)) {
    tags.push(usernameTag)
  }
  // A handle, not a subject: file it under "user" so it groups with other
  // social accounts instead of disappearing into the general pile.
  if (usernameTag) knownTagCategories[usernameTag] = 'user'
  renderPills()
  return [...tags]
}
