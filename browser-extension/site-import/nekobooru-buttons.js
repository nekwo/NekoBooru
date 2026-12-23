// Another NekoBooru's public page, https://<host>/b/<name>: "Add this booru" and, with a
// post open, "Import this post". The page is somebody else's and not trusted: it is known
// by its address and the tag its server puts in the head, nothing else is read from it,
// and only a real click does anything.
(() => {
  const FOLLOW_MS = 500

  // The booru this page is of, or null. The app can move on without a new page, and the
  // tag then still names the booru it began with.
  function currentPage() {
    const page = NekoBooruBoorus.publicBooruAt(location.href)
    const named = document.querySelector('meta[name="nekobooru-booru"]')?.getAttribute('content')
    return page && page.name === named ? page : null
  }

  const page = currentPage()
  if (window.top !== window || !page) return
  chrome.runtime.sendMessage({ type: 'nekobooru-booru-page-buttons' }).then(show, () => {})

  function show(offered) {
    if (!offered?.add && !offered?.import) return
    const host = document.createElement('div')
    // Closed: the page cannot reach the buttons or read what they say.
    const box = host.attachShadow({ mode: 'closed' })
    const row = document.createElement('div')
    Object.assign(row.style, { display: 'flex', gap: '8px', font: '600 13px/1.2 system-ui, sans-serif' })
    const add = button('Add this booru', `Show ${page.host} in your NekoBooru, where you can add it`, () => ({ type: 'nekobooru-add-booru' }))
    const importPost = button('Import this post', 'Import the original file and its tags to your NekoBooru', () => ({
      type: 'nekobooru-open-site-import', job: { kind: 'nekobooru', postId: currentPage()?.post },
    }))
    row.append(add, importPost)
    box.append(row)

    function follow() {
      const now = currentPage()
      add.hidden = !offered.add
      importPost.hidden = !offered.import || !now?.post
      host.style.cssText = `all: initial; position: fixed; right: 16px; bottom: 16px; z-index: 2147483000;${now ? '' : ' display: none;'}`
    }
    follow()
    document.documentElement.append(host)
    setInterval(follow, FOLLOW_MS)
  }

  function button(label, title, message) {
    const node = document.createElement('button')
    node.type = 'button'
    node.textContent = label
    node.title = title
    Object.assign(node.style, {
      padding: '9px 14px', border: '0', borderRadius: '999px', background: '#d6336c', color: '#fff',
      font: 'inherit', boxShadow: '0 4px 14px rgba(0, 0, 0, .3)', cursor: 'pointer',
    })
    node.addEventListener('click', async (event) => {
      if (!event.isTrusted) return
      node.disabled = true
      const answer = await chrome.runtime.sendMessage(message()).catch((error) => ({ error: error.message }))
      if (!answer?.ok) {
        node.textContent = 'That did not work'
        node.title = answer?.error || 'The extension did not answer. Reload this page.'
      }
      setTimeout(() => {
        node.disabled = false
        node.textContent = label
        node.title = title
      }, 2200)
    })
    return node
  }
})()
