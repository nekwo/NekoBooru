import { randomId } from './randomId.js'

// Talking to the NekoBooru browser extension, whose script in this page passes messages on.

/** Send it a message and give its answer of type `answerType`, or null when none comes in time. */
function ask(type, answerType, payload, { windowRef = window, timeoutMs }) {
  const requestId = randomId()
  return new Promise((resolve) => {
    const timeout = setTimeout(() => finish(null), timeoutMs)
    function finish(answer) {
      clearTimeout(timeout)
      windowRef.removeEventListener('message', onMessage)
      resolve(answer)
    }
    function onMessage(event) {
      if (event.source !== windowRef || event.origin !== windowRef.location.origin) return
      if (event.data?.type === answerType && event.data.requestId === requestId) finish(event.data)
    }
    windowRef.addEventListener('message', onMessage)
    windowRef.postMessage({ source: 'nekobooru-app', ...payload, type, requestId }, windowRef.location.origin)
  })
}

/** What the extension here can do, such as { installed: true, reverseSearch: true, signIn: true }; {} without it, or in a tab opened before it. */
export async function extensionAbilities(options = {}) {
  const answer = await ask('nekobooru-extension-ping', 'nekobooru-extension-pong', {}, { timeoutMs: 600, ...options })
  return answer ? { ...answer, installed: true } : {}
}

/** Have it do something ("reverse-search", "sign-in"). Rejects with why it would not. */
export async function askExtension(what, payload, options = {}) {
  const answer = await ask(`nekobooru-${what}-request`, `nekobooru-${what}-result`, payload, { timeoutMs: 1800, ...options })
  if (!answer) throw new Error('The NekoBooru browser extension did not respond. Reload or update the extension, then try again.')
  if (!answer.ok) throw new Error(answer.error || 'The browser extension could not do this.')
  return answer
}
