// Reading the browser's cookies for a site, and writing them the way yt-dlp reads
// them. For the upload popup and the sign-in window, which load this before their own.

function getBrowserCookies(details) {
  return new Promise((resolve, reject) => {
    try {
      chrome.cookies.getAll(details, (cookies) => {
        const lastError = chrome.runtime?.lastError
        if (lastError) {
          reject(new Error(lastError.message || 'Cookie permission denied'))
          return
        }
        resolve(cookies || [])
      })
    } catch (error) {
      reject(error)
    }
  })
}

function cookieFile(cookies) {
  return [
    '# Netscape HTTP Cookie File',
    '# Generated temporarily by the NekoBooru extension for yt-dlp.',
    ...cookies.map(formatNetscapeCookie),
    '',
  ].join('\n')
}

function formatNetscapeCookie(cookie) {
  const domain = `${cookie.httpOnly ? '#HttpOnly_' : ''}${cookie.domain || ''}`
  const includeSubdomains = (cookie.domain || '').startsWith('.') ? 'TRUE' : 'FALSE'
  const path = cookie.path || '/'
  const secure = cookie.secure ? 'TRUE' : 'FALSE'
  const expires = cookie.session ? '0' : String(Math.floor(cookie.expirationDate || 0))
  return [domain, includeSubdomains, path, secure, expires, cookie.name, cookie.value].join('\t')
}
