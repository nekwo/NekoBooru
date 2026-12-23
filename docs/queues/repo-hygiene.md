# Repository hygiene - open queue

The repository itself: the test suites and their known failures, gates, the
build and `frontend/dist`, packaging, docs, the 800-line file ceiling, shared
frontend/backend plumbing, dev tooling, and dead code. Rows: one line and a
pointer (`- [ ] **what** · area · evidence · status`); claim with
`**TAKEN <date> <who>**` before starting; the landing commit deletes the row.
Where a row and its evidence disagree, the evidence wins.

## Open

- [ ] **The phone app has not been built since its thumbnail change, so the changed screens were never compiled or tried; target: a release build, its unit tests, and a try on a phone. Here the Android Gradle plugin and libraries must be downloaded first (ask the owner), the Gradle wrapper file is missing, and `buildToolsVersion` 34.0.0 is not among the installed ones (35, 36.1, 37)** · android · `android/build-apk.bat`, `android/app/build.gradle.kts`, `PostThumb.kt`, `DetailScreen.kt` (9a5bf0b) · UNCLAIMED
- [ ] **`npm audit` lists 13 packages with known holes, all with fixes, vue (high) and vite (critical) among them; target: update the lock file and rebuild dist. Until then the weekly report fails** · hosting · `frontend/package-lock.json` · UNCLAIMED
- [ ] **Every thumbnail of a public booru takes about 4 ms of the server's one busy thread, most of it building the same two queries; remember what may be shown for as long as the database has not changed (`PRAGMA data_version`, asked on the same connection), so that closing a booru still works at once** · hosting, before many join · `publishing/routes/public.py` `send_file`, `publishing/posts.py` `find_post_of_file` · **TAKEN 2026-12-22 W6-library**
