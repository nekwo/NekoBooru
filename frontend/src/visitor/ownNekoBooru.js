// Where this visitor's own NekoBooru is. They type it once; it stays in this browser
// and is told to nobody, this server included.
const REMEMBERED = 'nekobooru.home'
const AT_HOME = /^(localhost|127\.|10\.|192\.168\.|172\.(1[6-9]|2\d|3[01])\.|\[|[^./:]+(:\d+)?(\/|$))/i

// 'https://neko.example.org' for whatever way it was typed, or '' when it is no web
// address. Without http:// or https://, one in the home network is asked by http.
export function homeFrom(typed) {
  const text = String(typed || '').trim()
  if (!text) return ''
  try {
    const url = new URL(/^[a-z][a-z0-9+.-]*:\/\//i.test(text) ? text : `${AT_HOME.test(text) ? 'http' : 'https'}://${text}`)
    return ['http:', 'https:'].includes(url.protocol) && url.hostname ? url.origin : ''
  } catch {
    return ''
  }
}

export function rememberedHome() {
  try {
    return homeFrom(localStorage.getItem(REMEMBERED))
  } catch {
    return ''
  }
}

export function rememberHome(home) {
  try {
    localStorage.setItem(REMEMBERED, home)
  } catch {
    // Asked again next time.
  }
}

// The page there that looks at a booru before it is added. The code of an invite link
// stays behind the #, which no server is sent.
export function addPage(home, address) {
  const [bare, code] = String(address).split('#')
  return `${home}/explore?add=${encodeURIComponent(bare)}${code ? `#${code}` : ''}`
}
