# Repository hygiene - open queue

The repository itself: the test suites and their known failures, gates, the
build and `frontend/dist`, packaging, docs, the 800-line file ceiling, shared
frontend/backend plumbing, dev tooling, and dead code. Rows: one line and a
pointer (`- [ ] **what** · area · evidence · status`); claim with
`**TAKEN <date> <who>**` before starting; the landing commit deletes the row.
Where a row and its evidence disagree, the evidence wins.

## Open
- [ ] **The Android app has no unit tests; add a JUnit source set and cover `searchLibrary` with the server's OR cases** · tests · `android/app/build.gradle.kts`, `android/app/src/main/java/com/nekobooru/app/data/LibrarySearch.kt` · **TAKEN 2026-12-22 L2**
