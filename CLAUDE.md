# CLAUDE.md

Guidance for Claude Code when working in this repository.

## What this is

NekoBooru — a self-hosted, multi-account booru-style image/video gallery.

- **Backend**: FastAPI + SQLAlchemy + SQLite, in [backend/](backend/)
- **Frontend**: Vue 3 + Vite + Pinia, in [frontend/](frontend/)
- **Browser extension**: MV3 extension in [browser-extension/](browser-extension/)
- **Optional AI auto-tagging**: local ONNX/torch model stack, off by default and not part of the base install

Every account has its own private library (posts, tags, pools), which it can share read-only with other accounts (`LibraryShare`). Endpoints take the user from `get_current_user` / `get_current_admin` in [backend/app/accounts/](backend/app/accounts/) (session cookie or API token), and reads are limited to `visible_owner_ids()` from the same package. Besides the sign-in routes, `/api/health` and `/api/info`, these take no user: `/api/auto-tags/infer` and `/api/auto-tags/worker-status`, which check the tagger worker token instead, and `/api/media/cdn/...`, which checks the signature in the link. The backend binds loopback by default.

---

## Rules

### 1. Never hardcode absolute paths

This is the most important rule in this repo. It applies to Python, JS, Vue, shell/batch/PowerShell scripts, docs, tests, and any file you create.

**Do not write** machine-specific paths like `X:\Documents\OSP\Nekobooru\NekoBooru\...`, `C:\Users\<name>\...`, `/home/<user>/...`, or hardcoded HuggingFace cache paths. They break every other machine, the packaged binary, and CI.

Instead:

- **Backend runtime locations** — always go through [backend/app/runtime_paths.py](backend/app/runtime_paths.py) / `settings` from [backend/app/core/config.py](backend/app/core/config.py): `settings.data_dir`, `settings.config_dir`, `settings.config_file`, `settings.models_dir`, `settings.logs_dir`, `settings.cache_dir`, `settings.runtimes_dir`. These already resolve correctly for source checkouts, frozen PyInstaller builds, and portable mode, and each honors a `NEKO_*` env override.
- **Locating files relative to code** — `Path(__file__).resolve().parents[N] / "..."`, never a literal root.
- **Scripts** — use the script's own directory (`%~dp0` in batch, `$PSScriptRoot` in PowerShell, `$(dirname "$0")` in sh) and relative paths from there.
- **Tests** — build temp dirs with `tempfile.TemporaryDirectory()` and point the `NEKO_*` env vars at them (see `AutoTagApiTestCase.setUpClass` in [tests/auto_tag_support.py](tests/auto_tag_support.py) for the established pattern).
- **Docs and comments** — refer to repo-relative paths (`backend/app/ai/auto_tagger/dispatch.py`), never absolute ones.
- **Model files** — resolve through `model_cache_status(model_id)` and the `_cached_file*` helpers, never by constructing a snapshot path by hand.

When you need to run a command against the project venv, use a repo-relative invocation (`venv/Scripts/python.exe` on Windows, `venv/bin/python` elsewhere) rather than pasting an absolute one into a committed file. Absolute paths typed into a terminal for a one-off command are fine; absolute paths *written into a file* are not.

### 2. Multi-agent runs: isolated worktree → fast-forward onto main

Any run with more than one agent working at once **must** isolate each agent, and no task is finished until its commit is on `main`. Never let two agents write to the same checkout.

**Per agent — work in its own worktree and branch:**

```bash
git worktree add ../nekobooru-<task> -b <task>    # from the repo root
# ...the agent works, tests, and commits inside ../nekobooru-<task>...
```

With the Agent tool, `isolation: "worktree"` does this for you. Never skip it when agents run concurrently.

**Integrate — fast-forward only, so main is never a merge mess:**

```bash
git -C ../nekobooru-<task> fetch origin           # or: git fetch, if main is local-only
git -C ../nekobooru-<task> rebase main            # replay onto current main first
git checkout main
git merge --ff-only <task>                        # fails loudly if it would not fast-forward
git worktree remove ../nekobooru-<task>
git branch -d <task>
```

If `--ff-only` is refused, main moved: go back to the worktree, rebase again, re-run the tests there, and retry. Never `--no-ff`, never force, never merge a branch whose tests you have not re-run after the rebase.

**Definition of done:** the change is on `main`, `main` builds, and `main`'s tests pass. A green branch is not done. Report the merged commit SHA. If integration is blocked, say so explicitly and leave the branch intact rather than reporting success.

**Running a wave of lanes efficiently** (few fat lanes, claim-then-dispatch, brief and report shapes, one batched landing): [docs/SUBAGENT_RUNBOOK.md](docs/SUBAGENT_RUNBOOK.md). Read it before orchestrating more than two subagents.

**Serialize the conflict-prone paths.** `frontend/dist/` is committed and built with content-hashed filenames, so two agents that both touch `frontend/src/` produce guaranteed, unmergeable conflicts. Give frontend work to a single agent, or have agents change only `frontend/src/` and rebuild `dist` once at integration time on `main`. The same applies to any single large file several agents want — most of all the [backend/app/ai/auto_tagger/](backend/app/ai/auto_tagger/) package.

### 3. Rebuild the frontend when you change it

`frontend/dist/` is **committed to the repo** — the packaged app serves it. After any change under `frontend/src/`, run `npm run build` in [frontend/](frontend/) and commit the regenerated `dist/` alongside the source change. See the recurring "Rebuild frontend assets" commits.

### 4. Keep AI dependencies optional

`torch`, `onnxruntime`, `transformers`, `llama-cpp-python` etc. live in `backend/requirements-tagger*.txt`, not `backend/requirements.txt`, and must never be imported at module scope in code that the base app loads. Import them **inside the function that needs them** (`import onnxruntime as ort` inside `_load()`), and gate availability through `runtime_available(model_id)` / `find_spec`. The base install and the shipped binary must keep working with none of them present.

### 5. Match the surrounding style

Python: `from __future__ import annotations`, dataclasses, `pathlib`, type hints, no docstring ceremony on small helpers. Vue: Composition API with `<script setup>`, Pinia stores. Avoid adding new dependencies.

### 6. 800 lines per file, split by functionality

No source file may exceed 800 lines. New modules aim for 200-800 lines, grouped by real functionality (a small composable or helper is fine when it is genuinely self-contained; don't shatter code into fragments to hit a number). A change that would push a file past 800 splits it first. Do not split further than that ceiling asks: half of the backend's modules are already under 100 lines. When a change touches a small module that has one user, merge it into that user, in a commit of its own. The files already over the ceiling are rows in [docs/queues/repo-hygiene.md](docs/queues/repo-hygiene.md); the template for splitting a view is the HomeView split (`25571e4`): components and composables beside the view, in its package, behaviour-preserving, with a mount test only if no test renders the view yet.

### 7. One concern per commit

Every commit carries exactly one change a reviewer could accept or revert on its own: one fix, one feature, one move, one doc update. Two fixes found together are two commits; a build-script tweak noticed while landing is its own commit, not part of the landing's queue edits. A code move (split, rename) never shares a commit with a behaviour change. `frontend/dist/` is always its own "Rebuild frontend assets" commit. Queue edits ride the commit that does the work (the landing commit deletes its row), or go alone when they are pure bookkeeping.

### 8. Few tests: what consumers use, and security

Write only two kinds of test:

- **Consumption**: use the feature the way its real consumer does and check what that consumer gets. For the backend that is an HTTP request, or a package's public functions when another package is the consumer; for the web app, the rendered view and what the user does in it; for the extension, the function or message its pages use.
- **Security**: a user, token or input that must be refused is refused. Cover login, admin-only actions, one account reaching another's library, path and URL handling, and secrets staying out of responses. Any change to one of these needs a test.

Keep them minimal:

- Look for an existing test first, and extend it rather than adding one beside it. One test per behaviour; a new edge case earns a test only if it broke, or would lose data or access.
- A bug fix gets one test that fails without the fix. A move, rename, restyle or doc change gets none: the existing tests are its check.
- Do not test private helpers, call order, constants, the framework, test helpers, or that a mock returns what it was told to. Do not assert on log text or source code, and do not add snapshots.
- Fake only what leaves the process or is slow (other sites, model inference, ffmpeg), not our own code.
- If a refactor breaks a test but no consumer would notice, the test is wrong: rewrite it against the consumer, or delete it. Prune such tests in files you are already changing, in their own commit; never delete the only cover for a consumer behaviour or a security rule.

Four guards check the repo's structure instead, and stay the exception: package boundaries (`tests/test_package_boundaries.py`), the web app's packages (`frontend/src/packageBoundaries.test.js`), the extension's folders (`frontend/src/extensionBoundaries.test.js`) and the shipped model-registry copies (`test_model_registry_is_served_once_for_every_surface`).

### 9. Ask the owner before adding a table, a setting or a policy

Agents fix defects on their own. Anything that adds a database table, a setting (on the Settings page or as an environment variable) or a policy (who may do what, what is refused, kept or deleted) needs the owner's yes first, for that very thing: a general "do all rows" does not cover it. File it as a row that says what the owner has to decide, and name the yes in the commit that builds it.

---

## Work tracking: the TODO queues

Follow-up work lives in queues, not in reports or chat. [docs/TODO.md](docs/TODO.md) points to one queue per surface under [docs/queues/](docs/queues/) and to active program plans; it holds no rows itself.

- **Row format**: `- [ ] **what is wrong and the target shape** · area · evidence (file + symbol, commit) · UNCLAIMED`. File it under the surface the work serves.
- **Claim before you start**: append `**TAKEN <date> <who>**` to the row and commit that alone. The landing commit deletes the row.
- **File as you go**: when work turns up a weakness (weak architecture, duplicated logic, missing states or tests, anything short of enterprise grade) or a follow-up outside your scope, fix the immediate defect narrowly and file a row for the rest in the same commit. If you are fixing it in this change, the commit is the record.
- **Subagents in a worktree don't edit the queues** (parallel appends conflict): they put each row verbatim in their report, naming the queue, and the orchestrator files it.

---

## Commands

All commands are relative to the repo root.

```bash
# Dev (both servers)
start-dev.bat          # Windows
./start-dev.sh         # Linux/macOS

# Backend only
cd backend && python run.py            # dev, port 8772
# Frontend only
cd frontend && npm run dev             # port 5173, proxies /api to 8772

# Backend tests (unittest; must be run from the tests/ dir)
cd tests && ../venv/Scripts/python.exe -m unittest discover -s . -p "test_*.py"    # Windows
cd tests && ../venv/bin/python -m unittest discover -s . -p "test_*.py"            # Linux/macOS

# Frontend tests (vitest)
cd frontend && npm run test

# Browser extension tests (plain node, one file at a time; from the repo root, in bash)
for t in browser-extension/*/*.test.js; do node "$t" || break; done

# Phone app's unit tests (JAVA_HOME: a JDK 17 or newer; build-apk makes the missing wrapper jar)
cd android && ./gradlew testDebugUnitTest

# Frontend production build (REQUIRED after src changes — dist/ is committed)
cd frontend && npm run build
```

Every suite passes on a clean tree: backend, frontend, and each `node browser-extension/<folder>/<name>.test.js`. A red test is a real failure. GitHub runs them all on every push (`.github/workflows/tests.yml`); there `NEKOBOORU_TESTS_NEED_ALL` makes a test that is skipped for a missing tool fail.

Env vars: `NEKO_PORT`, `NEKO_HOST`, `NEKO_DEBUG`, `NEKO_CORS_ORIGINS`, `NEKO_ALLOW_PRIVATE_FETCH`, plus the path overrides `NEKO_APP_DIR`, `NEKO_CONFIG_DIR`, `NEKO_CONFIG_FILE`, `NEKO_DATA_DIR`, `NEKO_LOGS_DIR`, `NEKO_MODELS_DIR`, `NEKO_RUNTIMES_DIR`, `NEKO_CACHE_DIR`, and `NEKO_TAGGER_WORKER_TOKEN` (with `NEKO_MANAGED`, `NEKO_TAGGER_WORKER_URL` too). For a public server: `NEKO_TRUSTED_PROXIES`, `NEKO_ORIGIN_SECRET`, `NEKO_HTTPS_ONLY`, `NEKO_SETUP_CODE`, `NEKO_MANAGED`, `NEKO_API_DOCS`; for object storage `NEKO_S3_*`. Every one is a field of `Settings` in `backend/app/core/config.py`.

---

## Layout

```
backend/app/
  main.py            FastAPI app
  core/              settings, database, settings store, hashing, tag-name spelling, backup
  runtime_paths.py   package-aware path resolution — the only place paths are decided
  public_addresses.py, public_proxy.py, process_limits.py   which addresses may be fetched, limits for programs we start
  ytdlp/             yt-dlp, in a process of its own (started by uploads/ytdlp.py)
  models/            SQLAlchemy tables, schema and migrations
  accounts/          sign-in, tokens, sharing, current user
  media/             FFmpeg, thumbnails, smaller copies, storage, pending uploads
  boorus/            every call to an outside booru: search, suggestions, imports, tag names
  tags/              tags, aliases, categories, implications, putting tags on posts
  ai/                taggers, tagging jobs, saved analysis, AI package install
  library/           posts, search, similar posts, pools, notes, comments
  publishing/        published boorus and the public API, for people without an account
  uploads/           files, URLs, yt-dlp, Fediverse and Pixiv imports, upload jobs
  sync/              change log, pull and push for the Android app
  system/            settings, app and yt-dlp updates, restart, diagnostics, tray icon
  web/               serving the built web app
  startup.py         preparing the database before the app starts
frontend/src/
  api/               every call to our own server
  ui/ media/         shared pieces, the viewer
  account/ boorus/ tags/ ai/ posts/ pools/   what the screens build on
  post/ upload/ gallery/ explore/ stats/ settings/ visitor/    one screen each (gallery is the home grid,
                     explore other people's NekoBoorus, visitor what somebody without an account sees)
  app/               header and router; main.js starts it
frontend/dist/       COMMITTED build output
browser-extension/   MV3 extension, plain scripts in one folder per feature
  shared/            helpers several features need (the web app imports four of them)
  capture/           what is under the pointer in a page, X's media, popups next to the click
  reverse-search/    SauceNAO, IQDB, TinEye, Google Lens, trace.moe
  boorus/            the boorus saved on the account, another NekoBooru's public page
  site-import/       one-click imports from Pixiv, the boorus and other NekoBoorus
  upload/            the upload popup (fetches the AI model registry; ships a fallback copy)
  picker/ options/   the insert-media popup and the settings page
  background/        the service worker's entry, wiring only
tests/               backend unittest suite
data/ config/ logs/ models/   gitignored runtime dirs
```

Every backend module sits in a package that may only import downwards, through the other package's door (order and doors: [docs/backend-package-map.md](docs/backend-package-map.md)). [tests/test_package_boundaries.py](tests/test_package_boundaries.py) enforces it; place every new module in its `PACKAGES` list. Moving backend code follows [docs/PACKAGE_RUNBOOK.md](docs/PACKAGE_RUNBOOK.md). Adding anything, in any part of the project, follows [docs/FEATURE_RUNBOOK.md](docs/FEATURE_RUNBOOK.md).

The web app follows the same rule: every file under `frontend/src/` is in a package that only imports downwards through the other package's `index.js`, and no screen imports another. `boorus`, `post`, `gallery` and `settings` are split again into folders with doors of their own (order and doors: [docs/web-package-map.md](docs/web-package-map.md), enforced by [packageBoundaries.test.js](frontend/src/packageBoundaries.test.js)).

The extension's folders follow it too, with global objects as doors: [docs/extension-package-map.md](docs/extension-package-map.md), enforced by [extensionBoundaries.test.js](frontend/src/extensionBoundaries.test.js) in the frontend suite.

Every setting on the Settings page is a row in [settings/parts/groups/](frontend/src/settings/parts/groups/), read through [settingsIndex.js](frontend/src/settings/parts/settingsIndex.js) (title, text, who it affects, search words); a control not listed there cannot be found by search.

Booru plumbing has single owners; change the rule there, not in a client:

- **Booru import rules** (post body, duplicate merge, display names, progress text, pacing/back-off): [browser-extension/shared/booru-import-rules.js](browser-extension/shared/booru-import-rules.js), loaded by the extension and imported by the web app through `frontend/src/boorus/sites/importRules.js`. Both suites run `browser-extension/shared/booru-import-rules.fixture.json`.
- **Tag-name mapping between boorus**: [backend/app/boorus/tag_names.py](backend/app/boorus/tag_names.py) for Danbooru, Sankaku and e621 and, browser-side for the aggregated search, `frontend/src/boorus/spelling/e621Names.js`.

---

## The auto-tagging system

Everything lives in the [backend/app/ai/auto_tagger/](backend/app/ai/auto_tagger/) package and is exposed by [backend/app/ai/routes/auto_tags.py](backend/app/ai/routes/auto_tags.py) under `/api/auto-tags`.

Its `__init__` is its door: the names the rest of `ai` uses. Two folders inside have a door of their own, `local_models/` and `taggers/`; `tests/test_package_boundaries.py` checks all three. A part looks up what it imported in its own globals, so a test patches the part that makes the call (`mock.patch("app.ai.auto_tagger.dispatch.runtime_available")`). State that is rebound at runtime (`_download_job`, `_load_job`, CUDA flags) lives in the part that owns it. Parts, lowest first (each imports only earlier ones):

- `core` — `AutoTagOptions` / `AutoTagResult`, file types, Qwen's default prompt
- `registry` — `MODEL_REGISTRY`, model file names and sizes, `ONNX_TAGGER_MODEL_IDS`, and the UI registry (`MODEL_FLAGS`, `PROFILE_MODEL_DEFAULTS`, `model_registry_payload`)
- `sensitivity` — the only place safe / sketchy / unsafe is decided: `safety_from_rating`, `normalize_safety_label`, combining models and video frames, `promote_safety`
- `results` — what every result goes through: tag filters, merging models and frames, `merge_with_existing`
- `options` — `load_options` / `validate_options`, tokens
- `local_models/` — `installed` (what the installed torch and onnxruntime can do, read without importing them; status answers use it), `runtime` (torch / ONNX / llama.cpp detection, `runtime_available`, `gpu_work_lock`, `create_onnx_session`), `cache` (`model_cache_status`, HF cache dirs, GGUF paths), `downloads` (`start_model_download`, `_download_lock`)
- `taggers/` — `semantic` (Qwen's prompt and reading its answer, tags out of OCR and transcript text), `media_io` (video frames, audio, the pictures Qwen is shown), `onnx_inputs` (the ONNX taggers' files `_cached_file*`, vocabularies, image tensors), `media_taggers` (OCR, Whisper, Qwen, Qwen GGUF), `onnx_taggers` (the `OnnxTagger` base and WD, PixAI, Camie, CL), `haruka_tagger` (EVA02, 98k tags), `haruka_lite` (the same at 8 bits: rewrites its download on the first load, and runs it with `haruka_lite.onnx` or, on a GPU, `haruka_lite_half.onnx`, both made by `scripts/build-haruka-lite-graph.py`), `catalog` (`tagger_for_model`, `vocabulary_tags`)
- `remote_worker` — the client side of a remote worker (its own endpoints are in [backend/app/ai/routes/worker.py](backend/app/ai/routes/worker.py))
- `loading` — `status`, the load queue, `_new_load_job`, unload/delete
- `dispatch` — `tag_media`, `_optional_image_results`, `_run_optional`, video

**Core pieces:**

- `MODEL_REGISTRY` — dict of `model_id -> metadata` (repo id, display name, download size, VRAM, required files/patterns). Drives downloads, cache status, and the Settings UI.
- Tagger classes — `WdTagger`, `PixAiTagger`, `CamieTagger`, `OcrTagger`, `WhisperTagger`, `QwenSemanticTagger`, `QwenGgufSemanticTagger`. Each is a lazily-loading singleton (`_wd_tagger`, `_camie_tagger`, ...) with `is_loaded()` / `ensure_loaded()` / `unload()` / `_load()` and a `tag_image()` (or `read_image()` / `analyze_*()`) that returns an `AutoTagResult`.
- `AutoTagOptions` — dataclass of every user-facing setting; persisted through `SettingsManager` and normalized by `validate_options()`. One `<model>Enabled` boolean per model (note: Camie's flag is the historically-named `characterModelEnabled`).
- `AutoTagResult` — tags / character_tags / copyright_tags / rating / safety / categories / evidence / model / error / duration_ms. Multiple models' results are merged by `combine_results()`.
- Dispatch — `tag_media()` → `_tag_image()` / `_tag_video_with_enrichers()` → `_optional_image_results()`, which checks each `opts.<model>Enabled` flag and calls `_unavailable_model_result(model_id) or _run_optional(model_id, ...)`.
- `tagger_for_model(model_id)` maps ids to singletons; `runtime_available(model_id)` declares which Python packages that model needs; `_model_runtime_providers(model_id)` reports the ONNX/llama.cpp providers in use.
- Downloads go through the HuggingFace hub with progress jobs (`start_model_download`, `_run_model_download_job`, `model_cache_status`, `delete_model_cache`).
- **Remote worker**: when `opts.remoteEnabled`, `tag_media()` forwards the file to another instance's `/api/auto-tags/infer` instead of running locally.

`onnxruntime-gpu` bundles no CUDA libraries. `_prepare_onnx_cuda_runtime()` preloads cuDNN 9 and the CUDA 12 runtime out of the installed torch (or `nvidia-*`) wheels before the first session is built — without it every ONNX tagger silently falls back to CPU on Windows. Adding the directory to the DLL search path is not sufficient; the libraries must actually be resident.

### Concurrency

Three separate mechanisms, easy to conflate:

- `gpu_work_lock` serializes everything that touches the GPU — `tag_media()`'s local inference, model loads, and unloads. Held **per media item**, not per job, so a queued load still gets a turn between images. Remote-worker tagging deliberately skips it (that GPU is on another machine). Lock order is always `gpu_work_lock` → the tagger's own `_lock`; do not invert it.
- **Downloads** are one job with a dynamic queue. `start_model_download()` appends to the running job instead of failing, and the worker re-reads the pending list each pass. The job is finalized under `_download_lock` in the same critical section that finds the queue empty — otherwise a model enqueued at that instant would be stranded in a finished job.
- **Model loads** are a `_load_queue` drained by a single worker thread. `start_model_load()` for a second model queues it; it must never return the in-flight job for a different model, which is what used to leave the UI polling a load that would never happen.

Bulk auto-tag jobs (`create_job` in [backend/app/ai/jobs.py](backend/app/ai/jobs.py)) run one at a time from their own queue, one unfinished job per account (a second gets a 409). The queue lives in the process: a restart ends what was waiting.

Posts saved with `tagAfterwards` wait in the table `post_tagging`, worked off one post at a time with turns between accounts ([backend/app/ai/tag_later.py](backend/app/ai/tag_later.py)); a restart goes on with them.

**ONNX helper toolkit** (reuse these rather than writing new preprocessing): `create_onnx_session`, `_onnx_input_image_size`, `_generic_onnx_image_tensor`, `_imagenet_tensor`, `_flatten_onnx_scores`, `_cached_file`, `_cached_file_by_suffix`, `_cached_tag_metadata_file`, `_read_tag_rows_from_csv`, `_read_tag_rows_from_json`, `normalize_tag`, `safety_from_rating`.

### Adding a new tagger model

A model id touches more places than you'd expect. Use `cl` or `pixai` (the two most recently added ONNX taggers) as the reference implementation and grep for one of them — every hit is a place you likely need a matching entry.

Backend ([backend/app/ai/auto_tagger/](backend/app/ai/auto_tagger/)):
1. `registry.py`: `MODEL_REGISTRY` entry (id, name, repoId, purpose, downloadSize, vramRequirement, `allowPatterns` / `requiredFiles` / `requiredFileKinds`, `revision`: the commit it is downloaded at, plus `expectedTotalBytes` and `downloadAll: False` for large or gated repos).
2. A tagger class + module-level singleton: for ONNX a subclass of `OnnxTagger` (`_reset`, `_load`, `_vocabulary_rows`, `tag_image`) in `taggers/onnx_taggers.py`, otherwise one in `taggers/media_taggers.py`.
3. `core.py`: `AutoTagOptions.<model>Enabled` field (defaults to `False`).
4. `taggers/catalog.py`: a `_TAGGERS` row.
5. An ONNX model: its id in `ONNX_TAGGER_MODEL_IDS` (`registry.py`), which covers its runtime check, providers and dispatch, and a case in `vocabulary_tags()` (`taggers/catalog.py`) if its vocabulary has a format of its own.
6. Any other model: a `runtime_available()` branch (`local_models/runtime.py`), and running it in `dispatch.py`'s `_optional_image_results()` when its flag is set; add it to the `visual_enrichers` condition in `_tag_video_with_enrichers()` if it should also see sampled video frames.
7. `loading.py`: `_new_load_job()` load-time estimate.

The model registry (one owner, served at `GET /api/auto-tags/registry` by `model_registry_payload()`):
8. `registry.py`: the model's `_MODEL_PIPELINE` row (its `AutoTagOptions` flag key, pipeline label and description, runtime packages). A new flag also gets a `MODEL_FLAGS` row, and a value in each `PROFILE_MODEL_DEFAULTS` stack. Nothing else reads a hand-copied model list: `system/shared_defaults.py` uses `MODEL_FLAG_KEYS`; the Settings, post, upload and batch views derive everything from [useAiModelRegistry.js](frontend/src/ai/useAiModelRegistry.js); the extension's [upload-ai-models.js](browser-extension/upload/upload-ai-models.js) fetches the registry.
9. Regenerate the two copies the clients ship, which `test_model_registry_is_served_once_for_every_surface` compares with the server: [aiModelRegistry.fixture.json](frontend/src/ai/aiModelRegistry.fixture.json) (the web tests' mock) and the `/* registry:start */ ... /* registry:end */` fallback in `upload-ai-models.js` (used when the server is unreachable). Both are `json.dumps(model_registry_payload(), indent=2)`.
10. Only for a semantic backend: its wording in `semanticBackendDescription()` in [useSettingsAiModels.js](frontend/src/settings/ai/useSettingsAiModels.js).
11. Rebuild `frontend/dist`.

Tests (`tests/test_auto_tags_*.py`, split by area; the API classes share `AutoTagApiTestCase` from [tests/auto_tag_support.py](tests/auto_tag_support.py)):
12. Add the id to the model-listing / download-all assertions in `test_auto_tags_api_models.py` and add a tagging test to `test_auto_tags_runtime.py` mirroring the existing `pixai` / `cl` cases, with a row in its missing-runtime table.

Docs: mention the model in [README.md](README.md)'s auto-tagging section.

---

## Gotchas

- Long-running greps over the repo root are slow because `venv/`, `node_modules/`, `build-venv/`, and `models/` are large — prefer the Grep tool (ripgrep, respects gitignore) over shelling out to `grep -r`.
- `data/`, `config/`, `logs/`, `models/` are gitignored runtime state — never commit them, and never assume their contents exist.
- The tests import `app.*` by inserting `backend/` on `sys.path`, so they must be run from `tests/`.
- Windows is the primary dev platform here, but everything must keep working on Linux/macOS and inside the PyInstaller build ([nekobooru.spec](nekobooru.spec)).
- The owner's own instance runs on port 8772. A dev server or backend you start for testing must use another port and a throwaway data dir (point every `NEKO_*` path at a temp folder). The dev proxy defaults to 8772, so point a test frontend elsewhere with `VITE_BACKEND` in `frontend/.env.local` or `frontend/.env.development.local` (gitignored by Vite's `*.local` convention) and delete it afterwards.
