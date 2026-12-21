# Backend package map (draft)

Status: steps 1 and 2 of the order of work are done, so nothing imports upwards
and `tests/test_package_boundaries.py` keeps it that way. The package folders do
not exist yet; that test holds the module-to-package list until they do. This
covers `backend/app/` only.

Goal: feature packages with one small public door each, importing only
downwards. It stays one app in one process, and API URLs do not change.

The import data comes from parsing every import in `backend/app/` (including the
ones inside functions) at `d1d288e`, then checking it against the layout below.

## Package map

Lowest first. A package may import the ones above it in this table, never the
ones below it.

| # | Package | Owns | Imports |
|---|---|---|---|
| 1 | `core` | config, paths, database engine, settings store, hashing, tag-name spelling, backup | nothing |
| 2 | `models` | tables, schema creation, migrations, default categories | core |
| 3 | `accounts` | users, sessions, tokens, shares, who may see or do what | core, models |
| 4 | `media` | ffmpeg, thumbnails, encoding, files waiting to become posts | core |
| 5 | `boorus` | every call to an outside booru | core, models, accounts |
| 6 | `tags` | tags, aliases, categories, merging, cleanup | core, models, accounts, boorus |
| 7 | `ai` | taggers, tagging jobs, stored analysis, AI runtime install | core, models, accounts, media, boorus, tags |
| 8 | `library` | posts, search, similarity, pools, notes, comments | core, models, accounts, media, boorus, tags, ai |
| 9 | `uploads` | file, URL and Fediverse uploads, upload jobs | core, models, accounts, media, ai, library |
| 10 | `sync` | change log, pull and push | core, models, accounts, media, tags, library |
| 11 | `system` | settings screen, updates, diagnostics, restart, yt-dlp | core, models, accounts, ai |
| 12 | `web` | serving the built frontend | core, accounts |
| - | `main.py`, `startup.py` | wiring only | everything |

```mermaid
flowchart TD
  main[main.py and startup.py] --> web & system & sync & uploads
  uploads --> library
  library --> ai
  sync --> library
  system --> ai
  ai --> tags & media
  tags --> boorus
  boorus --> accounts
  web --> accounts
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

## What pointed upwards

With that placement, five imports pointed the wrong way, from three causes. All
are fixed.

| Import | Why it existed | Fix |
|---|---|---|
| `booru_search`, `booru_suggest` -> `tagging` | both use `normalize_tag` | `normalize_tag` and `booru_spelling` are in `utils/tag_names.py` |
| `routers/tags` -> `auto_tagger` | read one flag, `booruSuggestEnabled` | `booru_suggest_enabled()` in `booru_suggest` reads the settings store |
| `database` -> `models`, `database` -> `services/sync` | `init_db` ran the whole startup sequence | schema and seeding are in `models/schema.py`; the sequence is in `startup.py` |

The startup sequence must keep its order: create and migrate tables, register the
sync listeners, seed the sync log, then seed categories. `map_sankaku_tags.py`
calls `init_db()` too and needs the full sequence, or its alias changes silently
stop reaching the sync log.

Four import cycles end up inside one package. The door rule allows them, but they
are worth removing:

| Cycle | Package | Fix |
|---|---|---|
| `media` <-> `video_encode` | media | put `_subprocess_options` in `media/process.py` |
| `site_imports` <-> `e621_names` | boorus | move `swapped_name` into `site_imports` |
| `posts` <-> `posts_optimize` | library | move `_post_by_sha256` into a library service |
| `upload_jobs` <-> `upload_job_runners` | uploads | split out the job state both use |

## Module inventory

Line counts are in brackets. `S/` is `services/`, `R/` is `routers/`.

| Package | Modules today | Move elsewhere |
|---|---|---|
| core | `config` [217], `runtime_paths` [141], `database` [87], `S/settings` [251], `S/backup` [57], `utils/hashing` [25], `utils/tag_names` [16] | from `S/settings`: `migrate_data_directory` to system |
| models | `models/*` (11 table modules and `schema` [428]) | - |
| accounts | `dependencies` [45], `S/auth` [115], `S/booru_access` [31], `R/auth` [360] | - |
| media | `S/media` [659], `S/video_encode` [143], `S/preview_encode` [65], `S/pixiv_ugoira` [104], `S/pending_uploads` [65] | - |
| boorus | `S/booru_search` [378], `S/booru_suggest` [445], `S/booru_lookup` [279], `S/site_imports` [523], `S/e621_names` [100], `S/online_image_search` [208], `R/booru_search` [151], `R/site_imports` [57] | Gelbooru credentials and shared HTTP in `S/booru_suggest` deserve their own files here |
| tags | `S/tagging` [339], `S/danbooru_alias_sync` [207], `S/entity_tag_cleanup` [120], `R/tags` [603] | - |
| ai | `S/auto_tagger/` (13 files), `S/auto_tag_jobs` [637], `S/ai_analysis` [396], `S/ai_runtime_installer` [470], `R/auto_tags` [386] | - |
| library | `S/search` [621], `S/similarity` [204], `S/content_md5` [64], `R/posts` [695], `R/posts_ai` [198], `R/posts_media` [132], `R/posts_optimize` [598], `R/pools` [253], `R/notes` [143], `R/comments` [113] | - |
| uploads | `S/upload_jobs` [789], `S/upload_job_runners` [709], `S/fediverse_import` [214], `R/uploads` [305], `R/uploads_fetch` [497], `R/uploads_fediverse` [27], `R/upload_jobs` [384] | - |
| sync | `S/sync` [219], `R/sync` [525] | its copy of post creation to library |
| system | `S/app_restart` [88], `S/runtime_diagnostics` [188], `S/update_service` [199], `S/ytdlp_manager` [223], `system_tray` [69], `R/settings` [662], `R/runtime` [60], `R/updates` [35] | dashboard and stats queries in `R/settings` to library (optional) |
| web | the end of `main.py` | - |
| top level | `main` [235], `startup` [32], `process_wait` [39], `ai_runtime_link` [80] | `/api/stats` in `main` to library |

`process_wait` and `ai_runtime_link` stay at the top of `app/`. The launchers
import them before config is loaded, and importing anything under `core` would
load config first.

## Doors

What code outside each package uses today, so the starting `__all__`. Routers are
not listed: only `main.py` imports them, directly from their module, so that a
light import does not load every route.

| Package | Door |
|---|---|
| core | `settings`, `runtime_paths`, `get_bundle_dir`, `SettingsManager`, `Base`, `async_session`, `get_db`, `dispose_engine` (new), `calculate_sha256`, `calculate_md5`, `create_backup`, `normalize_tag`, `booru_spelling` |
| models | the tables, `tag_detail_dict`, `ensure_default_categories` |
| accounts | `get_current_user`, `get_current_admin`, `visible_owner_ids`, `hash_password`, `booru_search_allowed`, `require_booru_search` |
| media | `prefer_unshimmed_media_tools`, `stop_media_tools`, `check_ffmpeg_available`, `get_video_info`, `get_media_info`, `create_thumbnail`, `convert_video_to_gif`, `optimize_media_to_temp`, `move_to_storage`, `preview_command`, `preview_decodes`, `normalize_frames`, `convert_ugoira_zip_to_mp4`, `validate_pixiv_ugoira_url`, `get_upload_path`, `register_upload` (new, replaces writing to `upload_tokens`), `remove_upload_token`, `normalize_upload_extension`, `MIME_TO_EXT` |
| boorus | `suggest_tags`, `booru_suggest_enabled` (new), `lookup_sankaku_name`, `lookup_e621_name`, `danbooru_names`, `SourceThrottled`, `DANBOORU`, `DANBOORU_USER_AGENT`, `MAX_NAME_LOOKUPS`, `copyrights_for_characters`, `find_exact_online_matches`, `gelbooru_credentials`, `save_gelbooru_credentials`, `delete_gelbooru_credentials`, `close_media_client` |
| tags | `log_posts_with_tag`, `process_tags_for_post`, `replace_tags_for_post`, `alias_tag`, `TagAliasConflict`, `SOCIAL_USER_TAG`, `clean_entity_tags` |
| ai | tagging: `tag_media`, `tag_media_async` (today `_tag_media_async`), `merge_with_existing`, `merge_similar_post_tags`, `promote_safety`, `preview_post`, `apply_post`; options: `load_options`, `validate_options`, `model_statuses`, `MODEL_FLAG_KEYS`, `MIRRORED_MODEL_FLAGS`; analysis: `save_analysis_from_result`, `list_post_analysis`, `update_post_analysis_description`, `set_manual_description`, `delete_post_analysis`, `semantic_analysis_condition`; install: `profiles`, `start_install`, `current_job`, `cancel_install` |
| library | `create_post`, `CreatePostRequest`, `compute_dhash`, `image_size`, `phash_for_media`, `run_backfill` |
| uploads | `recover_and_cleanup`, `cleanup_loop`, `stop_active_jobs` |
| sync | `register_sync_listeners`, `backfill_sync_log_if_empty` |
| system | `maybe_update_on_startup`, `restart_pending`, `exit_if_restarting`, `register_restart_handler`, `exit_when_server_stops`, `start_windows_tray` |
| web | `install_frontend` (new) |

`auto_tagger` keeps its own `__init__`, which holds state its parts and the tests
rely on. The `ai` door is a separate, explicit list. Only 8 `auto_tagger` names
need to cross it.

Post creation needs more than a door. The same steps (hash, store, thumbnail,
row, tags) are written three times, in `R/posts`, `R/sync` and
`R/posts_optimize`, and have drifted apart. The upload jobs also call the HTTP
handler as a function. One `library` service should own it.

## Order of work

Each step lands on its own with the tests passing.

1. **Boundary test.** Done.
2. **Fix the three causes** where the files are now. Done.
3. **`web`** out of `main.py`.
4. **Move packages from the bottom up**, one commit each, no behaviour changes.
   Turn on the "import only through the door" check per package as it moves.
5. **Merge post creation** into one library service, then remove the four
   cycles inside packages.

## Traps when moving files

- **Tests that stop testing.** About 16 patches (such as
  `booru_suggest.suggest_tags`) work only because the caller imports inside a
  function. Import from a door instead and the patch misses silently. Patch where
  the name is used.
- **`database.engine`** is replaced at run time by the tests. A door that
  re-exports it hands out a stale copy.
- **Folder depth.** `runtime_paths.py` finds the project with `parents[2]`. One
  folder deeper it would put `data/`, `config/` and `models/` in the wrong place.
  `main.py`'s frontend lookup has the same problem.
- **Name clashes.** `core/settings.py` beside a `settings` object, and
  `core/runtime_paths.py` beside a `runtime_paths` object, are ambiguous. Use
  `settings_store.py` and `paths.py`.
- **Packaging.** `nekobooru.spec` lists old module paths. Only a packaged build
  proves that part.
- **Route order** matters in `R/posts`, `R/uploads` and `main.py`.
- **Scripts.** Several root scripts and `scripts/` import these modules by path.
