// The words for what the server refuses, owned by browser-extension/shared/server-library.js
// for both the extension and this app. A plain script, so it is read off globalThis.
import '../../../browser-extension/shared/server-library.js'

export const { refusalText, rightsChanged } = globalThis.NekoBooruServerLibrary
