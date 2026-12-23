# Backend package map

Every module under `backend/app/` is in one of fourteen packages. Each has one small
public door, its `__init__.py`, and imports only packages below it. It is one app in
one process, but for `ytdlp`. `tests/test_package_boundaries.py` holds the order and fails on an import
that points upwards or goes past a door.

## Package map

Lowest first. A package may import the ones above it in this table, never the
ones below it.

| # | Package | Owns | Imports |
|---|---|---|---|
| 0 | `ytdlp` | yt-dlp, in a process of its own that has nothing else of the app in it | nothing |
| 1 | `core` | config, paths, database engine, settings store, hashing, tag-name spelling, backup, the visitor's address, limits on guessing, fetching what users link to from public hosts only | nothing |
| 2 | `models` | tables, schema creation, migrations, default categories | core |
| 3 | `accounts` | users, sessions, tokens, shares, signing up, terms, who may see or do what and how much room they get | core, models |
| 4 | `media` | ffmpeg, thumbnails, encoding, files waiting to become posts | core |
| 5 | `boorus` | every call to an outside booru, other NekoBoorus included, and which of those an account added | core, models, accounts, media |
| 6 | `tags` | tags, aliases, categories, merging, cleanup | core, models, accounts, boorus |
| 7 | `ai` | taggers, tagging jobs, stored analysis, AI runtime install | core, models, accounts, media, boorus, tags |
| 8 | `library` | posts, search, similarity, pools, notes, comments | core, models, accounts, media, boorus, tags, ai |
| 9 | `publishing` | offering a library, or part of it, to people without an account: published boorus, invites, the list of other servers' boorus, the public API | core, models, accounts, media, boorus, tags, library |
| 10 | `uploads` | file, URL and Fediverse uploads, upload jobs | core, models, accounts, media, boorus, ai, library |
| 11 | `sync` | change log, pull and push | core, models, accounts, media, tags, library |
| 12 | `system` | settings screen, updates, diagnostics, restart, yt-dlp, what waits for an admin | core, models, accounts, media, ai, library, publishing, uploads |
| 13 | `web` | serving the built frontend, the headers of every answer | core, accounts, media, publishing |
| - | `main.py`, `startup.py` | wiring only | everything |

```mermaid
flowchart TD
  main[main.py and startup.py] --> web & system & sync & uploads
  web --> publishing
  publishing --> library
  uploads --> library
  library --> ai
  sync --> library
  system --> publishing & uploads
  ai --> tags
  tags --> boorus
  boorus --> accounts & media
  accounts --> models
  models --> core
  media --> core
```

The diagram leaves out arrows already implied by a longer path. The table has
the full list.

Four placements are less obvious:

- **`boorus` is below `tags`.** Tag autocomplete, name mapping and alias syncing
  call the booru code. The booru code only wants `normalize_tag`, a pure string
  function.
- **`pending_uploads` is in `media`.** Creating a post turns an upload token into
  a file, so `library` and `sync` need it below them.
- **`backup` is in `core` and the AI installer in `ai`.** Tagging jobs take a
  backup first, and a GGUF model download starts the llama.cpp install.
- **`booru_access` is in `accounts`.** `/api/auth/me` reports the permission.

The startup sequence must keep its order: create and migrate tables, register the
sync listeners, seed the sync log, then seed categories. `map_sankaku_tags.py`
calls `init_db()` too and needs the full sequence, or its alias changes silently
stop reaching the sync log.

## Modules

| Package | Modules |
|---|---|
| ytdlp | `child` (what that process does, and how it answers), `public` (yt-dlp kept to public hosts), `answers` and `size_limit` (how much it may read and bring) |
| core | `config`, `database`, `settings_store`, `managed` (what a server run by a container refuses), `backup`, `background` (failures of work nobody waits for), `errors_told` (what an unforeseen error is answered with), `disk_room` (whether there is room for new files), `visitor` (who is asking, which proxy is believed), `attempts` (limits on guessing and on how much a visitor asks), `turns` (sharing slots between accounts), `hashing`, `tag_names`, `server_key` (what this server signs with), `public_fetch` (fetching from public hosts only) |
| models | the table modules, `schema` (migrations), `schema_change` (whether a start will change the tables), `data_repairs`, `default_categories`, `json_column` |
| accounts | `auth` (sessions, tokens), `passwords`, `sign_in`, `session_cookie`, `setup_code`, `sign_up` (whether people make their own account, and codes), `new_accounts` (what a new account starts with), `usernames`, `terms`, `admin_log` (what admins did), `current_user`, `users`, `leaving` (shutting an account out and removing its rows), `sharing` (whose libraries an account sees, and `Rights`: what in them it may change), `server_library` (which library everybody sees, who may add to it, where a new post goes), `permissions` (the ticks per account), `booru_access`, `storage` (room used, and the limit), `publishing_switch` (whether accounts may publish and invite), `hosting` (whether other people use this server, and work done only then), `refusals` (how a route says no), `server_paths`, `routes/` |
| media | `file_types`, `tools` (FFmpeg itself), `tool_run` (running it, with its time and memory limit, and the slots for conversions), `upload_check` (what a file really is, and its limits), `in_turn` (looking files over and decoding them, a few at a time), `metadata` (taking out what a file says about itself), `probe`, `thumbnails`, `optimize`, `video_encode`, `preview_encode`, `ugoira`, `orientation`, `storage` (the one door to stored pictures and thumbnails) with `local_folder` or `object_storage` (and `s3_signature`, `recent_thumbnails`, `copy_to_object_storage`) behind it, `serving`, `pending_uploads` |
| boorus | `hosts` (which addresses are a booru's), `dapi` (the interface Gelbooru and Safebooru share), `outbound` (addresses, credentials, back-off, log redaction), `suggest`, `search`, `in_library`, `gelbooru` (account, imports, categories), `gelbooru_media`, `other_servers` (asking another NekoBooru), `other_answers` (checking what it says), `saved` (those an account added), `relay` (passing on their files), `following` (what is new in the searches somebody follows there), `listed` (this server's list: what is offered, and whether it is still there), `moved` (believing that a server has a new address, and taking its boorus along), `regular_looks` (the one loop that asks other servers unbidden, and how gently), `finding` (boorus to look at, and hiding them), `tag_names`, `copyrights`, `exact_matches`, `routes/` |
| tags | `apply` (tags onto posts), `aliases` (aliases, merging), `lookup`, `search`, `site_names`, `danbooru_aliases`, `entity_cleanup`, `router` |
| ai | `auto_tagger/`, `post_tagging`, `similar_tags`, `jobs` (bulk), `tag_later` (posts saved first, tagged when their turn comes), `analysis`, `vocabularies`, `runtime_installer`, `routes/` |
| library | `posts` (creating a post, replacing its file), `from_upload` (one post of each upload, and having a job save a large one), `moving` (own posts into the server library), `editing`, `removing` (a post and its file for good), `written` (who wrote a comment or a note), `deleted_posts` (their files after some days, or one's own at once), `files_to_remove` (the only stored files that are ever cleared away), `tidying` (what is cleared out every hour), `take_down` (by an admin), `blocked_files`, `reports`, `stored_files`, `optimize`, `optimize_previews`, `lookup`, `query` (what a search means), `search` (running it), `similarity`, `stats`, `export` (the ZIP of a library), `image_cdn` (its settings, and links that open without a sign-in), `cdn_clearing` (having it drop what was deleted), `leaving` (removing deleted accounts); `after_start`, `backfill`, `content_md5`, `upright_sizes`, `bare_thumbnails`, `clean_videos`, `routes/` |
| publishing | `boorus` (what an owner chose, which boorus are open), `visibility` (which posts a visitor may see), `posts` (what a visitor gets of them), `copies` (their files without metadata), `invites` (a whole library for somebody on another server, until it is taken back), `directory` (this server's list: applying to another's, checking applications, deciding, finding this server's own beside it), `moved` (saying that this server has a new address, and hearing it of others), `routes/` (`owner`, `invites`, `directory`, `moved`, `public`, `shared`) |
| uploads | `ytdlp` (starting the process yt-dlp runs in, talking to it, stopping it) and `ytdlp_copy` (which yt-dlp that is); imports: `remote_files`, `booru_import`, `media_sites`, `url_download`, `ytdlp_download`, `fediverse_import`, `pixiv_ugoira`; jobs: `job_state`, `job_stages`, `file_jobs`, `clip_jobs` (with `video_source`, `video_download`, `clip_encode`), `publish`, `saving` (a large file of POST /api/posts), `job_retry`; `pieces` (files sent in pieces), `unfinished` (how many uploads an account may have open), `waiting` (the room they take), `left_over` (those that became no post, and deleting them); `tag_preview`; `routes/` |
| sync | `change_log`, `pull`, `push`, `router` |
| system | `shared_defaults`, `data_directory`, `app_updates`, `ytdlp_installed` (which yt-dlp there is, and whether it can run JavaScript), `ytdlp_updates` (with `ytdlp_wheels` for a packaged app), `restart`, `diagnostics`, `background_failures`, `readiness`, `image_cdn_check` (the admin's test of the CDN), `tray`, `routes/` |
| web | `frontend` (which files), `static_files` (how they are sent), `compressed_json`, `body_limit` (how much one request may bring), `answer_headers` (cache rule and protections on every answer), `browser_policy` (what a page may load and run), `origin_secret` (only what came through the CDN), `other_sites` (no change that another website asks for) |
| top level | `main`, `startup`; below everything: `runtime_paths`, `process_wait`, `ai_runtime_link`, `next_copy` (how a restart's next copy says why it could not start), `quick_load` (what makes a start load faster), `public_addresses` (which addresses the server may fetch) and `public_proxy` (the same for FFmpeg), `process_limits` (memory for one program, and stopping it with all it started) |

These stay at the top of `app/`, below every package (`base` in the test). The launchers
run the first three before config is loaded, and importing anything under `core` would
load config first. `core` passes on what others need of the last ones about addresses. Any
package may import `runtime_paths` and `process_limits` directly.

## Doors

A package's `__all__` is the list of what others may use. Routers are not on it: only
`main.py` imports them, directly from their module, so that a light import does not
load every route.

`ai` is the one package with sub-modules that have doors of their own, because one
job there has many moving parts: `auto_tagger` (a file in, its tags and rating out),
and inside it `local_models` (what this machine can run and download) and `taggers`
(one class per model). `auto_tagger/sensitivity.py` is the only place a safety rating
is decided. The order of the parts is in `auto_tagger/__init__.py`.

Every file enters a library through `library/posts.py`: `create_post` for a new post,
`replace_post_file` for an optimized one; `moving.py` uses its parts to take a post from
one library to another. That is where a blocked file is refused, metadata is removed for
the server library, and `accounts.library_for_new_post` is asked whose library it is.
Uploads, sync and upload jobs turn its exceptions into their own answers.

Somebody invited to a whole library is answered by the same code, with a booru that is never saved
(`publishing/invites.py`). What ends an invite is asked with every request; nothing remembers that it was open.

Another NekoBooru may be anybody. `boorus/other_servers.py` alone sends requests to one, over HTTPS, to public
hosts and without following it elsewhere; `other_answers.py` takes every field by its name, checked and cut
to a length, and never an address; `relay.py` passes on only what begins like a picture or video.

A deleted post keeps its file until `deleted_posts` takes it away, and then it is only a mark for sync
clients. A query that includes deleted posts and is about their files asks `has_file()` too.

Stored files are asked for through `media.original()` and `media.thumbnail()`; nothing else knows
where they are. With object storage most of what they can do takes a while: not on the event loop,
and not while the database is locked. Wherever a post goes out of sight, `clear_from_cdn` joins the
transaction. `Post.to_dict` has the server's own addresses; only `library/lookup.py`, which makes
the answers a browser shows, puts the CDN's in their place.

Every write asks `accounts.rights_of`: its `posts` is a condition for queries, its
`libraries` are those whose tags and pools the account may change too.

What somebody without an account may see is decided in `publishing/visibility.py` alone: its
condition stands beside every query of the public API, never in the visitor's search text. What
they get is built field by field in `publishing/posts.py`, never from `Post.to_dict()`, so that
a field added to a post stays private until it is named there.

Whether an account may do something is asked in `accounts/permissions.py`: `require_links` and
`require_ai` on a route, `may_still` where work had to wait. Every new way to fetch a link
or run a model asks there. Every table with an owner column belongs in `OWNER_COLUMNS`
(`accounts/users.py`), or deleting an account fails on it. A package above `library` whose
work belongs to an account ends it through `before_leaving`, as `uploads` does.

Work that would fill the machine takes a turn, so that one account cannot keep it from the others:
downloads in `uploads`' `network_slots`, conversions in `media.transcode_slots`. A job waits with
`turn(account)`, a request with `turn_for_request(account)`, which answers 503 `server_busy` after
half a minute.

How to add a feature: [FEATURE_RUNBOOK.md](FEATURE_RUNBOOK.md). How to move code, and the
traps: [PACKAGE_RUNBOOK.md](PACKAGE_RUNBOOK.md).
