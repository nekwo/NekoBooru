# Repository hygiene - open queue

The repository itself: the test suites and their known failures, gates, the
build and `frontend/dist`, packaging, docs, the 800-line file ceiling, shared
frontend/backend plumbing, dev tooling, and dead code. Rows: one line and a
pointer (`- [ ] **what** · area · evidence · status`); claim with
`**TAKEN <date> <who>**` before starting; the landing commit deletes the row.
Where a row and its evidence disagree, the evidence wins.

## Open

- [ ] **The phone app has not been built since its thumbnail change, so the changed screens were never compiled or tried; target: a release build, its unit tests, and a try on a phone. Here the Android Gradle plugin and libraries must be downloaded first (ask the owner), the Gradle wrapper file is missing, and `buildToolsVersion` 34.0.0 is not among the installed ones (35, 36.1, 37)** · android · `android/build-apk.bat`, `android/app/build.gradle.kts`, `PostThumb.kt`, `DetailScreen.kt` (9a5bf0b) · UNCLAIMED
- [ ] **Nobody outside has tried to break in; target: a security review of sign-in, sharing, uploads, fetching and publishing once the "before opening to others" rows are done** · hosting, before opening to others, last · wave 5 · UNCLAIMED
- [ ] **Nobody knows how many visitors one server can take; target: one load test with many visitors on a large library, whose numbers go in the hosting guide** · hosting, before many join · wave 5 · UNCLAIMED
- [ ] **`npm audit` lists 13 packages with known holes, all with fixes, vue (high) and vite (critical) among them; target: update the lock file and rebuild dist. Until then the weekly report fails** · hosting · `frontend/package-lock.json` · UNCLAIMED
- [ ] **The optional AI requirements are in no report of known holes; target: they are looked up too** · hosting · `backend/requirements-tagger*.txt`, `known-holes.yml` · UNCLAIMED
- [ ] **`requirements.txt` has only lower bounds, so two builds of one version can differ; target: a locked list for the image** · hosting · `Dockerfile` · UNCLAIMED
- [ ] **The package-boundary test of the web app can pass its 5 s limit on a busy disk; target: a longer one** · tests · `packageBoundaries.test.js` · **TAKEN 2026-12-22 W4-web**
