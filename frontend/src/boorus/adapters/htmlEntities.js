// The HTML-entity decoder for the Gelbooru-family adapters: the dapi JSON
// escapes tag strings and sources ('&gt;_&lt;', '?a=1&amp;b=2'). Owned by
// browser-extension/shared/html-entities.js for both the extension and this app; a
// plain script, imported for its side effect like the one in importRules.js.
import '../../../../browser-extension/shared/html-entities.js'

export const { decodeHtmlEntities: decodeEntities } = globalThis.NekoBooruEntities
