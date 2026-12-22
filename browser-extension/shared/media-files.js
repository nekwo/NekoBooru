// Small helpers for media in hand, for the service worker and the extension's
// pages: naming a downloaded file, and carrying one through a message.
;(function installMediaFiles(root) {
  // The file name in a URL, with an extension from the MIME type when it has
  // none.
  function filenameFromUrl(raw, mime = '', fallback = 'nekobooru-media') {
    let name = ''
    try {
      name = decodeURIComponent(new URL(raw).pathname.split('/').pop())
    } catch {
      // Not a URL, or a malformed escape: use the fallback.
    }
    name ||= fallback
    const ext = mime.split(';')[0].split('/')[1]
    return ext && !/\.[a-z0-9]+$/i.test(name) ? `${name}.${ext.replace('jpeg', 'jpg')}` : name
  }

  function blobToDataUrl(blob) {
    return new Promise((resolve, reject) => {
      const reader = new FileReader()
      reader.onload = () => resolve(String(reader.result || ''))
      reader.onerror = () => reject(reader.error || new Error('Could not encode media file.'))
      reader.readAsDataURL(blob)
    })
  }

  root.NekoBooruMediaFiles = { filenameFromUrl, blobToDataUrl }
})(globalThis)
