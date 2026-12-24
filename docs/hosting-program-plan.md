# Hosting and shared boorus: how the rows are worked

The queues hold the rows; this page holds their order, who touches what, and the
answers one lane needs from another before both are built. Decisions about shared
boorus stand in [shared-boorus-plan.md](shared-boorus-plan.md). Every row follows
[FEATURE_RUNBOOK.md](FEATURE_RUNBOOK.md); lanes follow
[SUBAGENT_RUNBOOK.md](SUBAGENT_RUNBOOK.md). Rows are claimed as `W<wave>-<lane>`.

Started 2026-12-22. The owner's word: all rows, several lanes, clean modules that reach
only down, landed waves are pushed without asking.

## Where new code lives

| Job | Package |
|---|---|
| Visitor's address, limits on attempts, "managed" switch, disk room, backups | `core` |
| Passwords, setup code, sign-up, codes, terms, what an account may do, whose library may be seen or changed | `accounts` |
| What a file really is, its limits, where files are stored | `media` |
| Posts in libraries, duplicates, removing and blocking | `library` |
| Upload jobs | `uploads` |
| Fair turns between accounts | `core` (`FairSlots`); the slots for conversions in `media` |
| Asking other servers: saved boorus, relay | `boorus` |
| Offering to other servers: published boorus, invites, lists, server key | `publishing` (new, above `library`) |
| Headers and cache rules of what is served | `web` |

A rule has one owner and is called, never written again. An import that would point up
means the code sits in the wrong package.

## Waves

Waves 1 (`24ae18f`), 2 (`4a8099a`), 3 (`3523087`), 4 (`c2f3cbb`) and 5 (`cc0143c`) landed on 2026-12-22, wave 6 on 2026-12-23.

| Wave | Lanes | Rows |
|---|---|---|
| 1 | accounts, serving, files, web | Password limit, setup code, secure cookie, password rules, visitor's address / cache rule, browser protections, closed API pages, origin secret, readiness, managed switch, backup before an upgrade, disk room / same picture in two libraries, checked uploads, fair turns, whose post it is (server) / comments, whose post it is and what may be changed (screens), screens for lane "accounts" |
| 2 | accounts, library, web for admins, web for uploading (with the extension) | Server library (B, C), shared uploads (D), ticks, storage limit, booru access per account, sign-up, terms, leaving / remove and block, reports |
| 3 | publishing, files, packaging, web | Stage 0 and 1 of shared boorus / image CDN, clearing it, storage door / container image, hosting guide, fair turns, known holes / the screens of both, tags and pools of the server library |
| 4 | boorus, uploads, web, extension and phone | Stages 2 to 6, the booru tick / uploads in pieces, tagging after saving, deleted posts' files, file names |
| 5 | boorus, uploads, accounts, files | What wave 4 left open / the security review's findings (accounts; files, fetching and publishing) / load test |
| 6 | video, uploads, library | What wave 5 left open, final sweep by someone who built none of it |

The phone's half of wave 4 landed on 2026-12-23, once the app could be built. It shows what its
account added to the server library (wave 2), not the rest of that.

## Answers fixed for wave 1

The web lane builds on these before the server lanes land. A server lane that must differ
says so in its report.

- `GET /api/auth/status` -> `{ hasUsers, setupCodeNeeded, minPasswordLength }`. Nothing else for
  someone who is not signed in.
- `POST /api/auth/bootstrap-admin` also takes `setupCode`. Wrong or missing when needed: 403,
  `detail: { code: "setup_code_wrong", message }`.
- `POST /api/auth/password` `{ current, new }` -> `{ ok: true }`; the session that asked stays, every other
  session and token ends. Wrong current password: 403, `{ code: "wrong_password", message }` (never 401, which
  clients take for a lost session). Too short, here and wherever a password is set: 422, `{ code:
  "password_too_short", message }`.
- Too many attempts, for sign-in and the two above: 429 with `Retry-After`, `{ code: "too_many_attempts",
  message, retryAfter }`.
- `GET /api/auth/me` also has `managed` (true when the server is run by a container: updates, restart, AI
  install and moving the data folder are refused with 403 `{ code: "managed", message }`).
- Every post, in lists, alone and in sync, also has `sharedBy` (the owner's name, `null` when it is yours) and
  `canEdit`.
- `GET /api/posts`, `/api/posts/{id}/neighbors` and the tag suggestions take `library`: missing for all you may
  see, `mine`, or `user:<name>`. A name that shares nothing with you answers as an empty library.
- Wherever posts are searched with `q` (the first two, `/api/boorus/{id}/posts`, and the public `/boorus/{name}/posts` and `/shared/posts`), `hide`
  takes the safety levels to leave out: `safe`, `sketchy`, `unsafe`, with commas between, e.g. `hide=sketchy,unsafe`. It holds whatever `q`
  says, which `-safety:unsafe` in the text does not after an `OR`. Any other word: 422. Clients that still send the text keep working.
- `PUT /api/posts/{id}` takes `addTags` and `removeTags` in place of `tags`, the whole list: every other tag the post has by then stays. Both kinds: 422.

## Answers fixed for wave 2

Refusals keep the shape `detail: { code, message }`. Everything under `/api/admin` is for admins only.

**What an account may do** (lane accounts)

- Columns on `users`: `can_browse_boorus`, `can_download_links`, `can_use_ai` (all on by default),
  `can_add_to_server_library` (off), `storage_limit` (bytes, `NULL` for none).
- `GET /api/auth/users` and `PATCH /api/auth/users/{id}` have `may: { browseBoorus, downloadLinks, useAi,
  addToServerLibrary }` (a patch may name only some) and `storageLimit`; the list also has `storageUsed`.
  `GET /api/auth/me` has the same `may`, but as it works out: with the server's own switches applied and always
  true for `addToServerLibrary` when the admin asks. `canBrowseBoorus` stays for older clients.
- Without the tick: 403 `not_allowed`; for boorus still `booru_search_disabled`.
- `GET /api/account/storage` -> `{ used, limit }`: every post the account added, the server library's included.
  Over the limit: 403 `storage_limit_reached`, before the file is kept.

**Making accounts** (lane accounts)

- `GET /api/auth/status` also has `signUp: "off" | "code" | "open"` and `hasTerms`.
- `POST /api/auth/sign-up` `{ username, password, code }` answers as a sign-in does. 403 `sign_up_off`, 403
  `sign_up_code_wrong`, 409 `username_taken`, and the limits of wave 1.
- `GET/PUT /api/admin/sign-up` `{ mode }`. `GET/POST /api/admin/sign-up-codes` with `{ label, uses, days }`
  (`null`: without limit) -> `{ id, label, usesLeft, expiresAt, createdAt }`, and `code` once, when made;
  `DELETE /api/admin/sign-up-codes/{id}`.
- `GET /api/auth/terms` -> `{ text }`, for anyone, `null` when off. `GET/PUT /api/admin/terms` `{ enabled, text }`.

**Leaving** (lane accounts; the code that touches files sits in `library`)

- `GET /api/account/export` streams a ZIP of the account's files with their tags, so no second copy is kept here.
- `POST /api/account/delete` `{ password }`, `DELETE /api/admin/users/{id}`. 403 `wrong_password`, 409 `last_admin`,
  409 `is_server_library`.

**What admins did** (`accounts.record_admin_action`, on `main` before the lanes start)

- `GET /api/admin/log?before=<id>` -> `{ entries: [{ id, admin, action, about, at }], more }`. Nothing changes or
  deletes an entry. Actions are recorded in the same transaction as what they tell of.

**The server library** (lane library)

- `GET/PUT /api/admin/server-library` `{ name, everyoneShares, removeMetadata }`; `name: null` for none, which also ends
  `everyoneShares`. `GET /api/admin/server-library/preview?name=` -> `{ posts }`, to tell what becomes visible.
- `GET /api/auth/me` has `serverLibrary: { name, mayAdd, mustAdd } | null`.
- Every way to add a post takes `library: "mine" | "server"`. Missing means `mine`, or `server` for an account that must.
  403 `must_share` for `mine` when it must, 403 `server_library_closed` for `server` when it may not.
- Pools have `sharedBy` and `canEdit` like posts. The booru "in library" answer is `{ postId, shared, thumbUrl }`: `shared` when only a
  library shared with you has it.
- Posts also have `inServerLibrary` and `addedBy` (a name, `null` when the library's own account did).
- `POST /api/posts/to-server-library` `{ postIds }` -> `{ moved, skipped: [{ postId, reason }] }`, for one's own posts.

**Reports and blocking** (lane library)

- `POST /api/posts/{id}/report` `{ reason }` for a post somebody shares with you. They go to the admins (the default
  while question 7 of the shared boorus plan is open).
- `GET /api/admin/reports` -> open ones, `[{ id, post, owner, reportedBy, reason, at }]`; `GET /api/admin/reports/{id}/file`;
  `POST /api/admin/reports/{id}/dismiss`.
- `POST /api/admin/posts/{id}/remove` `{ block, everywhere }` for a post the admin can see or that is reported ->
  `{ removed, otherCopies }`. `GET /api/admin/blocked-files`, `DELETE /api/admin/blocked-files/{sha256}`.
  Adding a blocked file: 403 `file_blocked`.

## Answers fixed for wave 3

**Publishing** (lane publishing: package `publishing`, above `library`, below `web`)

- `GET/PUT /api/admin/publishing` `{ enabled }`: whether accounts here may publish at all. Off by default; turning it off
  closes every booru at once. `GET /api/auth/me` has `mayPublish`.
- `GET /api/publishing/booru?library=mine|server` -> the booru or `null`; `PUT` the same address saves it, `DELETE` removes it.
  `server` is for admins. A booru is `{ name, title, description, contact, ratings: [], requiredTags: [], excludedTags: [],
  everything, keepMetadata, showSources, listed, searchEngines, enabled, address }`. `name`: 3 to 40 of a-z, 0-9 and `-`; taken: 409
  `name_taken`. Neither a tag nor `everything`: 422 `nothing_chosen`. Publishing off: 403 `publishing_off`.
- `POST /api/publishing/booru/preview?library=` with a booru that need not be saved, and `page` -> `{ posts, total, page, pages }` in the
  public shape, with the addresses of our own API. One function decides, for the preview and for visitors.
- Public, without sign-in, no cookie read: `GET /api/public/v1/server`, `/boorus/{name}`, `/boorus/{name}/posts?q=&hide=&page=&limit=&sort=&order=`,
  `/boorus/{name}/posts/{id}`, `/boorus/{name}/tags?q=`, `/boorus/{name}/media/{thumbs|posts}/{file}`; `GET /api/public/v1/boorus` for those
  that are `listed`.
  - booru: `{ apiVersion: 1, name, title, description, contact, posts, adult, updatedAt }`
  - posts: `{ posts, total, page, pages }`; a post is `{ id, sha256, md5, extension, fileSize, width, height, duration, rating, tags:
    [{ name, displayName, category, color }], createdAt, source, fileUrl, thumbUrl, fileChanged }`. `fileChanged`: the file sent is not the
    one the hashes are of, because its metadata was taken out. Addresses begin with `/api/public/`.
  - 404 for unknown, unpublished and switched off alike; 429 with `Retry-After`; 400 for `fav:` and `pool:` in `q`.
- `/b/<name>` answers the web app's page with the booru's title, `<meta name="nekobooru-booru" content="<name>">`, and keeps search engines
  out unless `searchEngines`; 404 (with the page) when there is no such booru.

**Pictures through a CDN** (lane files)

- `GET/PUT /api/admin/image-cdn` `{ enabled, address, linkHours, cloudflareZone, cloudflareToken }`; the token is write-only, the answer has
  `cloudflareTokenSet`. `POST /api/admin/image-cdn/new-key` ends every link given out. `POST /api/admin/image-cdn/test` -> `{ ok, message }`.
  The server makes the signing key itself.
- While it is on, `contentUrl` and `thumbUrl` of posts are full CDN addresses, the time and signature in the path, the same for everyone
  in the same window. Off: exactly as today. Sync, exports and the public API keep our own addresses.
- `/api/media/posts/...` and `/api/media/thumbs/...` keep working with a sign-in. A download as GIF or anything that must be saved, copied or
  read by a script may use them: `/api/media/posts/<first two of sha256>/<sha256><extension>`.

**Where files are** (lane files): `media` has one door for stored pictures and thumbnails; nothing else reads `posts_dir` or `thumbs_dir`.
The local folder is the default; `NEKO_S3_*` choose object storage.

## Answers fixed for wave 4

**Saved boorus** (lane boorus: `boorus`; needs the booru tick, `booru_search_disabled` as everywhere)

- A saved booru is `{ id, kind: "nekobooru", source: "nb<id>", address, host, name, title, adult, private, order, addedAt, state }`; `state`:
  `ok`, `unreachable`, `gone`. `GET /api/boorus` -> `{ boorus: [] }`; `POST /api/boorus` `{ address }` (a `/b/<name>` address or an invite link);
  `PUT /api/boorus/order` `{ ids }`; `DELETE /api/boorus/{id}`.
- `POST /api/boorus/preview` `{ address }` -> `{ previewId, address, host, name, title, description, contact, posts, adult, private,
  added, samples: [{ thumbUrl }] }`. The samples are asked by `previewId`, which lives for minutes: nothing but `preview` and adding takes an address.
- `GET /api/boorus/{id}/posts?q=&hide=&page=&limit=&sort=&order=`, `/posts/{postId}`, `/tags?q=`, `/media/{thumbs|posts}/{file}`: the public shapes of
  wave 3, with `fileUrl` and `thumbUrl` on our own server. Refusals: 422 `booru_address_wrong`, 409 `already_added`, 404 `booru_gone`,
  502 `booru_unreachable`, 503 `booru_busy` with `Retry-After`.
- `POST /api/uploads/from-booru` `{ booruId, postId }` -> `{ token }`, as every other way to fetch, for `POST /api/posts`.
- "Already in library" goes by `sha256s` with the key `nb<id>:<postId>`.

**Invites** (lane boorus: `publishing`)

- `GET/PUT /api/admin/invites` `{ enabled }`, off by default; `/me` has `mayInvite`. `GET /api/publishing/invites?library=mine|server` ->
  `{ invites: [{ id, label, createdAt, expiresAt, redeemedAt, lastUsedAt }] }`; `POST` `{ label, days }` -> the same with `link`, told once;
  `DELETE /api/publishing/invites/{id}`. `server` is for admins. Off: 403 `invites_off`.
- The link is `https://<host>/invite#<code>`; the code is not in the address a server or a preview robot sees. It works once.
- `POST /api/public/v1/invites/redeem` `{ code }` -> `{ token, title }`. With `Authorization: Bearer`, `/api/public/v1/shared` and below it `/posts`,
  `/posts/{id}`, `/tags`, `/media/...` answer in the public shapes for the whole library. Never kept by a CDN. Metadata is always taken out.

**Finding boorus** (lane boorus: `publishing`, the key in `core`)

- `GET /api/public/v1/server` also has `publicKey`. `GET /api/public/v1/directory` -> `{ boorus: [{ address, title, note, adult }] }`;
  `POST /api/public/v1/directory/applications`, signed.
- Applying: `POST /api/publishing/applications` `{ server, note, library }`. Deciding: `GET/PUT /api/admin/directory` `{ taking }`,
  `GET /api/admin/directory/entries` -> `[{ id, address, title, note, state, keyChanged, at, decidedBy, problem, checkedAt }]` (`problem`: `closed` or `unreachable`, and then nobody is offered it), `POST .../entries/{id}` `{ state: "listed" | "refused" | "removed" }`.
- `GET /api/boorus/find` -> `{ here: [], listed: [], neighbours: [{ via, ... }] }` for the browse page; `here` are this server's own, at `/b/<name>`, which is also how they are hidden. A booru may have `showAdded` (off): those its owner added
  are at `GET /api/public/v1/boorus/{name}/neighbours`. `POST /api/boorus/hidden` `{ address }`, `DELETE`; an admin's `everyone: true` hides it for all.

**Following** (lane boorus)

- `GET/POST /api/boorus/follows` `{ booruId, q }` -> `{ id, booruId, q, newCount, checkedAt, problem }`, `DELETE /api/boorus/follows/{id}`,
  `GET /api/boorus/new?page=` -> posts with `follow` and `source`, `POST /api/boorus/new/seen` `{ followId | null }`.

**Uploads** (lane uploads)

- In pieces: `POST /api/uploads/pieces` `{ name, size }` -> `{ id, pieceSize, received }`; `PUT /api/uploads/pieces/{id}?offset=` with the bytes ->
  `{ received }`, 409 `wrong_offset` with `received`; `GET` and `DELETE /api/uploads/pieces/{id}`; `POST .../finish` -> `{ token }`, as `POST /api/uploads`
  gives. `POST /api/upload-jobs/{id}/content-from` `{ piecesId }`, or `{ token }` of any upload, for a job. Clients use it for files larger than one piece.
- Tagging after saving: `POST /api/posts`, publishing a job and sync push take `tagAfterwards: true` and answer at once with `tagging: "waiting"`.
  `GET /api/posts/tagging?ids=` -> `{ posts: { <id>: { state: "waiting" | "running" | "done" | "failed", message } } }`. It survives a restart. Without the
  field all is as before. `POST /api/posts/tagging` `{ postIds, profile }` queues posts that are there already, and answers the same.
- Deleted posts: `GET/PUT /api/admin/deleted-posts` `{ days }`, `null` (never) by default; `GET .../preview?days=` -> `{ posts, bytes }`.
  `GET /api/account/storage` also has `deleted`; `POST /api/account/deleted-posts/remove` -> `{ removed, bytes }`, at once and for good.
  What was removed this way cannot be restored: 410 `file_gone`.
- Posts have `originalName` where the client sent one.
