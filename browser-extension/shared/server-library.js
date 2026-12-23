// Where a new post goes - your own library, or the one everyone on the server
// sees - and what the server's refusals mean in words. Owned here once for both
// clients: the extension's upload popup and import page (library-picker.js), and
// the web app (frontend/src/posts/uploadLibrary.js, frontend/src/api/refusals.js).
//
// A plain script, like booru-import-rules.js. No DOM, chrome.* or fetch.
;(function installServerLibrary(root) {
  const MINE = 'mine'
  const SERVER = 'server'
  const LABELS = { [MINE]: 'My library', [SERVER]: 'Server library' }
  const EVERYONE_SEES = 'Everyone on this server will see this.'

  // `me` is the answer of GET /api/auth/me, `wanted` the remembered choice.
  //   offered  whether there is a choice: only for who may add to the server library
  //   public   everything this account adds is seen by everyone, choice or not
  //   library  what to send with a new post. Always said when the server knows about
  //            it, so that a changed setting refuses the post instead of moving it;
  //            left out for a server too old to know
  function placeFor(me, wanted) {
    if (!me || !('serverLibrary' in me)) return { offered: false, public: false, library: undefined }
    const server = me.serverLibrary || null
    const must = server?.mustAdd === true
    const itself = Boolean(server?.name) && server.name === me.username
    const offered = !must && !itself && server?.mayAdd === true
    return {
      offered,
      public: must || itself,
      library: must || (offered && wanted === SERVER) ? SERVER : MINE,
    }
  }

  const REFUSALS = {
    must_share: 'On this server, everyone shares what they add. Look at where this goes, then try again.',
    server_library_closed: 'You cannot add to the server library any more. Choose “My library” or ask an admin.',
    file_blocked: 'An admin has blocked this file on this server.',
    deleted_by_admin: 'This file was deleted from the server library. Ask an admin to restore or add it.',
    storage_limit_reached: 'Your space on this server is full. Delete something, or ask an admin for more.',
    not_allowed: 'Your account may not do this here. An admin can allow it.',
  }
  // After one of these, what is known about the account is out of date.
  const RIGHTS_CHANGED = ['must_share', 'server_library_closed', 'not_allowed']

  // The `detail` of a refused request in words, '' when it is none of these.
  function refusalText(detail) {
    return REFUSALS[detail?.code] || ''
  }

  function rightsChanged(detail) {
    return RIGHTS_CHANGED.includes(detail?.code)
  }

  const api = { MINE, SERVER, LABELS, EVERYONE_SEES, placeFor, refusalText, rightsChanged }
  root.NekoBooruServerLibrary = api
  if (typeof module !== 'undefined' && module.exports) module.exports = api
})(globalThis)
