# Repository hygiene - open queue

The repository itself: the test suites and their known failures, gates, the
build and `frontend/dist`, packaging, docs, the 800-line file ceiling, shared
frontend/backend plumbing, dev tooling, and dead code. Rows: one line and a
pointer (`- [ ] **what** · area · evidence · status`); claim with
`**TAKEN <date> <who>**` before starting; the landing commit deletes the row.
Where a row and its evidence disagree, the evidence wins.

## Open

- [ ] **No container image; target: one with FFmpeg and the built web app, not run as root, data, config and logs on mounted folders, listening on all addresses, built by the release workflow** · hosting, before opening to others · `.github/workflows/release.yml`, `runtime_paths.py` (`NEKO_*`) · UNCLAIMED
- [ ] **No hosting guide; target: one page with working example files: a single copy (stop the old one before starting the new), a normal attached disk and no network share (SQLite WAL), HTTPS in front, which `NEKO_*` to set, continuous database backup (Litestream or like it), backup of pictures and settings, and a restore that was really carried out once** · hosting, before opening to others · `core/database.py`, `README-SERVICE.md` · UNCLAIMED
- [ ] **In a container the app update, yt-dlp update, restart, AI install and move-data-folder controls make no sense or break it; target: one "managed" switch (env) that refuses them on the server and hides them in Settings** · hosting, before opening to others · `system/routes/`, `ai/routes/runtime_install.py`, `main.lifespan` (`update_ytdlp_if_due`) · **TAKEN 2026-12-22 W1-serving+W1-web**
- [ ] **The phone app has not been built since its thumbnail change, so the changed screens were never compiled or tried; target: a release build, its unit tests, and a try on a phone. Here the Android Gradle plugin and libraries must be downloaded first (ask the owner), the Gradle wrapper file is missing, and `buildToolsVersion` 34.0.0 is not among the installed ones (35, 36.1, 37)** · android · `android/build-apk.bat`, `android/app/build.gradle.kts`, `PostThumb.kt`, `DetailScreen.kt` (9a5bf0b) · UNCLAIMED
- [ ] **Nobody outside has tried to break in; target: a security review of sign-in, sharing, uploads and fetching once the "before opening to others" rows are done, and known holes in dependencies, FFmpeg and Pillow reported by the release workflow** · hosting, before opening to others, last · `.github/workflows/release.yml` · UNCLAIMED
- [ ] **Trouble goes unnoticed, and an update changes the database without a backup; target: a copy of the database before a schema change, a warning to the admin when the disk is nearly full (uploads are refused before it is), failed background work shown on the diagnostics page, and one load test with many visitors whose numbers go in the hosting guide** · hosting, before opening to others (backup and disk), rest hosting, before many join · `startup.init_db`, `core/backup.create_backup`, `system/diagnostics.py` · **TAKEN 2026-12-22 W1-serving**
- [ ] **A failed bring-up-to-date of older posts is only logged; target: it calls `core.record_failure`, so diagnostics show it** · hosting · `library/after_start.run_backfill` · UNCLAIMED
