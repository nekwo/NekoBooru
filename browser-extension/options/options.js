const instanceInput = document.getElementById('instance')
const apiTokenInput = document.getElementById('api-token')
const saveTweetTagInput = document.getElementById('save-tweet-tag')
const saveTweetUsernameInput = document.getElementById('save-tweet-username')
const saveSourcePageUrlInput = document.getElementById('save-source-page-url')
const saveMediaUrlInput = document.getElementById('save-media-url')
const booruSuggestInput = document.getElementById('booru-suggest')
const booruSuggestState = document.getElementById('booru-suggest-state')
const saveBtn = document.getElementById('save')
const testBtn = document.getElementById('test')
const status = document.getElementById('status')
const loginUsernameInput = document.getElementById('login-username')
const loginPasswordInput = document.getElementById('login-password')
const loginBtn = document.getElementById('login')
const logoutBtn = document.getElementById('logout')
const loggedOutView = document.getElementById('logged-out-view')
const loggedInView = document.getElementById('logged-in-view')
const loggedInUsername = document.getElementById('logged-in-username')

// Booru suggestions are an instance setting, not a browser one, so this page
// can only offer the switch once it has reached the instance. Null means "not
// loaded" - saving must then leave the server's value alone rather than push
// an unchecked box over it.
let booruSuggestLoaded = null

init()

async function init() {
  const stored = await chrome.storage.sync.get([
    'instanceUrl',
    'apiToken',
    'accountUsername',
    'saveTweetTag',
    'saveTweetUsername',
    'saveSourcePageUrl',
    'saveMediaUrl',
  ])
  if (stored.instanceUrl) instanceInput.value = stored.instanceUrl
  if (stored.apiToken) apiTokenInput.value = stored.apiToken
  saveTweetTagInput.checked = stored.saveTweetTag !== false
  saveTweetUsernameInput.checked = stored.saveTweetUsername === true
  saveSourcePageUrlInput.checked = stored.saveSourcePageUrl !== false
  saveMediaUrlInput.checked = stored.saveMediaUrl === true
  refreshLoginView(stored.apiToken, stored.accountUsername)

  saveBtn.addEventListener('click', save)
  testBtn.addEventListener('click', testConnection)
  loginBtn.addEventListener('click', login)
  logoutBtn.addEventListener('click', logout)
  // Re-read the instance setting when the URL is pointed somewhere else.
  instanceInput.addEventListener('change', () => loadInstanceOptions())
  loadInstanceOptions()
}

function refreshLoginView(token, username) {
  const loggedIn = Boolean(token)
  loggedOutView.classList.toggle('hidden', loggedIn)
  loggedInView.classList.toggle('hidden', !loggedIn)
  if (loggedIn) loggedInUsername.textContent = username || '(saved token)'
}

// Logs in against the instance directly and stores the token it returns -
// an alternative to generating one in the web UI and pasting it into the
// "Use an API token instead" field below. Session cookies don't work here:
// this page is a different site from the instance, so a SameSite=Lax
// session cookie set by /api/auth/login would never be sent back on the
// extension's later cross-site fetches.
async function login() {
  const url = normalize(instanceInput.value)
  if (!url) {
    setStatus('Enter the instance URL above first.', 'error')
    return
  }
  if (!/^https?:\/\//i.test(url)) {
    setStatus('URL must start with http:// or https://', 'error')
    return
  }
  const username = loginUsernameInput.value.trim()
  const password = loginPasswordInput.value
  if (!username || !password) {
    setStatus('Enter your username and password.', 'error')
    return
  }
  setStatus('Logging in…', 'working')
  try {
    const res = await fetch(`${url}/api/auth/token-login`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ username, password, label: 'Browser Extension' }),
    })
    if (!res.ok) {
      const detail = (await res.json().catch(() => null))?.detail
      if (res.status === 429) throw new Error(tooManyAttempts(res.headers.get('Retry-After') || detail?.retryAfter))
      throw new Error(detail?.message || detail || `HTTP ${res.status}`)
    }
    const data = await res.json()
    await chrome.storage.sync.set({ instanceUrl: url, apiToken: data.token, accountUsername: data.username })
    await NekoBooruLibraryPicker.forget()
    apiTokenInput.value = data.token
    loginPasswordInput.value = ''
    refreshLoginView(data.token, data.username)
    setStatus(`Logged in as ${data.username}! You can now right-click images to upload them.`, 'success')
    loadInstanceOptions()
  } catch (e) {
    setStatus(`Could not log in: ${e.message}`, 'error')
  }
}

function tooManyAttempts(seconds) {
  const minutes = Math.ceil(Number(seconds) / 60)
  const wait = !(minutes > 0) ? 'later' : minutes === 1 ? 'in a minute' : `in ${minutes} minutes`
  return `too many attempts, try again ${wait}.`
}

// Ends a token that is not kept here any more, at the server that made it. Nobody
// waits for it: a server that is gone, or from before 4.9, keeps the token as it is.
// One that was pasted (no name with it) may be in use elsewhere, so it stays too.
function endToken({ instanceUrl, apiToken, accountUsername }) {
  if (!instanceUrl || !apiToken || !accountUsername) return
  fetch(`${normalize(instanceUrl)}/api/auth/token`, {
    method: 'DELETE',
    headers: { Authorization: `Bearer ${apiToken}` },
    keepalive: true, // also when this page is closed right away
  }).catch(() => {})
}

async function logout() {
  const prior = await chrome.storage.sync.get(['instanceUrl', 'apiToken', 'accountUsername'])
  await chrome.storage.sync.remove(['apiToken', 'accountUsername'])
  endToken(prior)
  await NekoBooruLibraryPicker.forget()
  apiTokenInput.value = ''
  refreshLoginView(null, null)
  setStatus('Logged out.', 'success')
}

// The address in the field may be typed, not saved: only the saved one knows the account.
async function loadInstanceOptions() {
  const url = normalize(instanceInput.value)
  booruSuggestLoaded = null
  booruSuggestInput.disabled = true
  const { instanceUrl } = await chrome.storage.sync.get('instanceUrl')
  if (!url) {
    booruSuggestState.textContent = 'Set your instance URL to change this.'
    return
  }
  if (!NekoAuth.isOn(instanceUrl, url)) {
    booruSuggestState.textContent = 'Save this address and log in to change this.'
    return
  }
  booruSuggestState.textContent = 'Reading this setting from your instance…'
  try {
    const res = await NekoAuth.authFetch(`${url}/api/auto-tags/settings`)
    if (res.status === 401) throw new Error('log in first')
    if (!res.ok) throw new Error(`HTTP ${res.status}`)
    const settings = await res.json()
    booruSuggestLoaded = settings.booruSuggestEnabled === true
    booruSuggestInput.checked = booruSuggestLoaded
    const me = await NekoAuth.authFetch(`${url}/api/auth/me`)
    const isAdmin = me.ok && (await me.json()).isAdmin === true
    booruSuggestInput.disabled = !isAdmin
    booruSuggestState.textContent = (booruSuggestLoaded
      ? 'On. Remote tags appear in the popup marked with the board they came from.'
      : 'Off. The popup can only suggest tags already in your library.')
      + (isAdmin ? '' : ' Only an admin of the instance can change this.')
  } catch (e) {
    booruSuggestState.textContent = `Could not read it from the instance (${e.message}). You can also change this in the web UI.`
  }
}

// The instance settings endpoint replaces the whole auto-tagging block, so the
// current settings have to be re-read and handed back with the one key changed.
async function saveBooruSuggest(url) {
  if (booruSuggestLoaded === null || booruSuggestInput.checked === booruSuggestLoaded) return
  const res = await NekoAuth.authFetch(`${url}/api/auto-tags/settings`)
  if (!res.ok) throw new Error(`HTTP ${res.status}`)
  const current = await res.json()
  const put = await NekoAuth.authFetch(`${url}/api/auto-tags/settings`, {
    method: 'PUT',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({
      settings: { ...current, booruSuggestEnabled: booruSuggestInput.checked },
    }),
  })
  if (!put.ok) throw new Error(`HTTP ${put.status}`)
  booruSuggestLoaded = booruSuggestInput.checked
}

function normalize(url) {
  return url.trim().replace(/\/+$/, '')
}

function setStatus(message, kind) {
  status.textContent = message
  status.className = `status ${kind || ''}`
  status.classList.remove('hidden')
}

async function save() {
  const url = normalize(instanceInput.value)
  if (!url) {
    setStatus('Please enter an instance URL.', 'error')
    return
  }
  if (!/^https?:\/\//i.test(url)) {
    setStatus('URL must start with http:// or https://', 'error')
    return
  }
  const prior = await chrome.storage.sync.get(['instanceUrl', 'apiToken', 'accountUsername'])
  // A token belongs to the server that made it. Another server gets none of it, only
  // what was put in for it.
  const moved = Boolean(prior.instanceUrl) && !NekoAuth.isOn(prior.instanceUrl, url)
  const leftBehind = moved && Boolean(prior.apiToken) && apiTokenInput.value.trim() === prior.apiToken
  if (leftBehind) apiTokenInput.value = ''
  if (moved) booruSuggestLoaded = null
  const newToken = apiTokenInput.value.trim()
  // If the token field was hand-edited (pasted, cleared) rather than left as
  // whatever login()/init() put there, the username label attached to the
  // old token no longer applies to it.
  const accountUsername = newToken === prior.apiToken ? prior.accountUsername : undefined
  await chrome.storage.sync.set({
    instanceUrl: url,
    apiToken: newToken,
    accountUsername: accountUsername || '',
    saveTweetTag: saveTweetTagInput.checked,
    saveTweetUsername: saveTweetUsernameInput.checked,
    saveSourcePageUrl: saveSourcePageUrlInput.checked,
    saveMediaUrl: saveMediaUrlInput.checked,
  })
  if (newToken !== prior.apiToken) endToken(prior)
  await NekoBooruLibraryPicker.forget()
  refreshLoginView(newToken, accountUsername)
  if (leftBehind) {
    loadInstanceOptions()
    setStatus('Saved. This is another server, so you are logged out here. Log in above, or paste an API token made on this server.', 'error')
    return
  }
  // The browser-side options are saved either way; only the instance one can
  // fail here, so it reports itself without taking the rest down with it.
  try {
    await saveBooruSuggest(url)
  } catch (e) {
    setStatus(`Saved, but booru tag suggestions could not be changed on the instance: ${e.message}`, 'error')
    loadInstanceOptions()
    return
  }
  setStatus('Saved! You can now right-click images to upload them.', 'success')
  if (booruSuggestLoaded === null) loadInstanceOptions()
}

async function testConnection() {
  const url = normalize(instanceInput.value)
  if (!url) {
    setStatus('Enter an instance URL first.', 'error')
    return
  }
  setStatus('Testing...', 'working')
  try {
    const res = await fetch(`${url}/api/health`)
    if (!res.ok) throw new Error(`HTTP ${res.status}`)
    const data = await res.json()
    setStatus(`Connected to ${data.service || 'NekoBooru'}! Nyaa~`, 'success')
    loadInstanceOptions()
  } catch (e) {
    setStatus('Could not reach instance: ' + e.message, 'error')
  }
}
