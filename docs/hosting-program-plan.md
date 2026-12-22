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

| Wave | Lanes | Rows |
|---|---|---|
| 1 | accounts, serving, files, web | Password limit, setup code, secure cookie, password rules, visitor's address / cache rule, browser protections, closed API pages, origin secret, readiness, managed switch, backup before an upgrade, disk room / same picture in two libraries, checked uploads, fair turns, whose post it is (server) / comments, whose post it is and what may be changed (screens), screens for lane "accounts" |
| 2 | accounts, library, web, extension and phone | Server library (B, C), shared uploads (D), ticks, storage limit, booru access per account, sign-up, terms, leaving / remove and block, reports |
| 3 | publishing, files, packaging, web | Stage 0 and 1 of shared boorus / image CDN, clearing it, storage door / container image, hosting guide |
| 4 | boorus, uploads, web, extension and phone | Stages 2 to 6 / uploads in pieces, tagging after saving |
| 5 | - | Load test, security review, final sweep by someone who built none of it |

The phone rows need the app to build; they go when it does.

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
