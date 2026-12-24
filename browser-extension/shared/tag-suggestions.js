// The drop-down of tag names under a tag box: drawing it, and moving through
// it with the keyboard. What to look up and what picking a tag does stay with
// the page.
;(function installTagSuggestions(root) {
  // `list` is the page's <ul>; `pick(tag)` is called for a click, or Enter on the marked row.
  function attach(list, pick) {
    let tags = []
    let selected = -1

    // With `keepSelected` the rows down to the marked one stay where they are.
    function show(nextTags, { keepSelected = false } = {}) {
      if (!keepSelected) selected = -1
      tags = root.NekoBooruTagLookup.keepChosen(tags, selected, nextTags)
      draw()
    }

    function hide() {
      tags = []
      selected = -1
      list.classList.add('hidden')
    }

    function draw() {
      list.innerHTML = ''
      if (!tags.length) {
        hide()
        return
      }
      list.append(...tags.map(row))
      list.classList.remove('hidden')
    }

    function row(tag, index) {
      const li = document.createElement('li')
      li.className = index === selected ? 'selected' : ''
      if (tag.categoryColor) li.style.borderLeftColor = tag.categoryColor
      const name = document.createElement('span')
      name.className = 'tag-name'
      name.textContent = tag.name
      const count = document.createElement('span')
      count.className = 'tag-count'
      if (tag.remote) {
        // Not in the library: show whose count it is, since it is not yours.
        name.append(Object.assign(document.createElement('em'), {
          className: 'tag-category',
          textContent: tag.category || '',
        }))
        count.classList.add('remote')
        count.textContent = `${tag.source} ${shortCount(tag.remoteCount)}`
        count.title = `Not in your library. ${tag.remoteCount} posts on ${tag.source}.`
      } else {
        count.textContent = tag.usageCount ?? ''
      }
      li.append(name, count)
      li.addEventListener('mousedown', (e) => {
        e.preventDefault()
        pick(tag)
      })
      return li
    }

    // True when the key was for the list: arrows, Escape, or Enter on a marked row.
    function handleKey(e) {
      if (!tags.length) return false
      if (e.key === 'Enter' && selected >= 0) {
        e.preventDefault()
        pick(tags[selected])
      } else if (e.key === 'ArrowDown') {
        e.preventDefault()
        selected = (selected + 1) % tags.length
        draw()
      } else if (e.key === 'ArrowUp') {
        e.preventDefault()
        selected = selected <= 0 ? tags.length - 1 : selected - 1
        draw()
      } else if (e.key === 'Escape') {
        hide()
      } else {
        return false
      }
      return true
    }

    return { show, hide, handleKey }
  }

  function shortCount(count) {
    const value = Number(count) || 0
    if (value >= 1000000) return `${(value / 1000000).toFixed(1)}M`
    if (value >= 1000) return `${(value / 1000).toFixed(1)}k`
    return String(value)
  }

  root.NekoBooruTagSuggestions = { attach }
})(globalThis)
