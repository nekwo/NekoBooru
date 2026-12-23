// The window that asks before an upload may use the reader's sign-in to a video site.
// It opens for an upload on the saved NekoBooru that the site refused without one. What
// the video is comes from that server, not from the page that asked. No cookie is read
// before "Allow once"; then only those of that one site go, and only to that server.

// `hosts`: where its videos are. `signedIn`: cookies it only has for somebody signed in,
// any one of them; without that list, any cookie will do.
const SITES = [
  { name: 'YouTube', domain: 'youtube.com', hosts: ['youtube.com', 'youtu.be'], signedIn: ['LOGIN_INFO', '__Secure-3PSID', 'SID'] },
  { name: 'Reddit', domain: 'reddit.com', hosts: ['reddit.com', 'redd.it'], signedIn: ['reddit_session'] },
  { name: 'Rumble', domain: 'rumble.com', hosts: ['rumble.com'] },
  { name: 'Odysee', domain: 'odysee.com', hosts: ['odysee.com', 'lbry.tv'] },
]
// Without https, a login may go to this computer and the network at home, not across the internet.
const HOME = [
  /^[^.:]+$/, /\.(localhost|local|lan|internal|home\.arpa)$/,
  /^(?=[\d.]+$)(127|10|192\.168|169\.254|172\.(1[6-9]|2\d|3[01])|100\.(6[4-9]|[7-9]\d|1[01]\d|12[0-7]))\./,
  /^\[(::1|f[cd]|fe[89ab])/,
]
const CLOSE_AFTER_MS = 1500

const byId = (id) => document.getElementById(id)
let server = ''
let jobUrl = ''
let site = null

function siteOf(url) {
  try {
    const { protocol, hostname } = new URL(url)
    if (!/^https?:$/.test(protocol)) return null
    return SITES.find(({ hosts }) => hosts.some((host) => hostname === host || hostname.endsWith(`.${host}`))) || null
  } catch {
    return null
  }
}

function mayCarryALogin(url) {
  const { protocol, hostname } = new URL(url)
  return protocol === 'https:' || HOME.some((home) => home.test(hostname))
}

function say(text, kind) {
  byId('status').textContent = text
  byId('status').className = `status ${kind}`
}

function whyNot(error) {
  if (error instanceof TypeError) return `${server} could not be reached.` // how fetch() says it
  if (error.status === 401) return 'Log in to NekoBooru in the extension’s settings first, then try again.'
  if (error.status === 404) return 'The extension is logged in to another account than the page, or the upload is gone.'
  return error.message
}

async function open() {
  const { instanceUrl } = await chrome.storage.sync.get('instanceUrl')
  server = String(instanceUrl || '').trim().replace(/\/+$/, '')
  if (!server) return say('Set the address of your NekoBooru in the extension’s settings first.', 'error')
  if (!mayCarryALogin(server)) {
    return say(`${server} has no https, so others could read your login on its way there. Nothing was sent.`, 'error')
  }
  jobUrl = `${server}/api/upload-jobs/${encodeURIComponent(new URLSearchParams(location.search).get('job') || '')}`
  let job
  try {
    job = await NekoBooruServer.ask(jobUrl)
  } catch (error) {
    return say(whyNot(error), 'error')
  }
  site = siteOf(job.sourceUrl)
  if (!site) return say('This works for videos on YouTube, Reddit, Rumble and Odysee only.', 'error')
  byId('site').textContent = site.name
  byId('site-host').textContent = site.domain
  byId('server').textContent = new URL(server).host
  byId('video').textContent = job.source?.title || job.sourceUrl
  byId('question').classList.remove('hidden')
  say('', '')
}

async function allow() {
  byId('allow').disabled = true
  byId('site-link').classList.add('hidden')
  say('Sending your sign-in…', 'working')
  try {
    const cookies = await getBrowserCookies({ domain: site.domain })
    if (!cookies.some(({ name }) => !site.signedIn || site.signedIn.includes(name))) {
      byId('site-link').href = `https://www.${site.domain}/`
      byId('site-link').classList.remove('hidden')
      say(`You are not signed in to ${site.name} in this browser. Nothing was sent.`, 'error')
      byId('allow').disabled = false
      return
    }
    // Not on to wherever that server might point.
    await NekoBooruServer.ask(`${jobUrl}/sign-in`, { method: 'POST', redirect: 'error', json: { cookies: cookieFile(cookies) } })
  } catch (error) {
    say(whyNot(error), 'error')
    byId('allow').disabled = false
    return
  }
  byId('question').classList.add('hidden')
  say('Done. It goes on in NekoBooru.', 'success')
  setTimeout(() => window.close(), CLOSE_AFTER_MS)
}

byId('allow').addEventListener('click', allow)
byId('cancel').addEventListener('click', () => window.close())
open()
