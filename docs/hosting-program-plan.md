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
| Upload jobs and their fair turns | `uploads` |
| Asking other servers: saved boorus, relay | `boorus` |
| Offering to other servers: published boorus, invites, lists, server key | `publishing` (new, above `library`) |
| Headers and cache rules of what is served | `web` |

A rule has one owner and is called, never written again. An import that would point up
means the code sits in the wrong package.

## Waves

Wave 1 landed 2026-12-22 (`24ae18f`), wave 2 the same day (`4a8099a`).

| Wave | Lanes | Rows |
|---|---|---|
| 1 | accounts, serving, files, web | Password limit, setup code, secure cookie, password rules, visitor's address / cache rule, browser protections, closed API pages, origin secret, readiness, managed switch, backup before an upgrade, disk room / same picture in two libraries, checked uploads, fair turns, whose post it is (server) / comments, whose post it is and what may be changed (screens), screens for lane "accounts" |
| 2 | accounts, library, web for admins, web for uploading (with the extension) | Server library (B, C), shared uploads (D), ticks, storage limit, booru access per account, sign-up, terms, leaving / remove and block, reports |
| 3 | publishing, files, packaging, web | Stage 0 and 1 of shared boorus / image CDN, clearing it, storage door / container image, hosting guide |
| 4 | boorus, uploads, web, extension and phone | Stages 2 to 6 / uploads in pieces, tagging after saving |
| 5 | - | Load test, security review, final sweep by someone who built none of it |

The phone rows, and the phone's half of wave 2 and 4, need the app to build; they go when it does.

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
- Pools have `sharedBy` and `canEdit` like posts. The booru "in library" answer is `{ postId, shared }`: `shared` when only a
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
