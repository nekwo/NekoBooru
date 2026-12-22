# Repository hygiene - open queue

The repository itself: the test suites and their known failures, gates, the
build and `frontend/dist`, packaging, docs, the 800-line file ceiling, shared
frontend/backend plumbing, dev tooling, and dead code. Rows: one line and a
pointer (`- [ ] **what** · area · evidence · status`); claim with
`**TAKEN <date> <who>**` before starting; the landing commit deletes the row.
Where a row and its evidence disagree, the evidence wins.

## Open

- [ ] **The app version is written in three places with two values (4.0.0 and 4.1.0); keep one and read it everywhere** · backend · `backend/app/main.py` (twice), `backend/app/services/runtime_diagnostics.py`, `backend/app/services/update_service.py` · **TAKEN 2026-12-21 queue wave**
- [ ] **The yt-dlp cookies file name is spelled in three places; give settings one `ytdlp_cookies_file`** · backend · `backend/app/routers/settings.py`, `backend/app/routers/uploads_fetch.py`, `backend/app/services/upload_jobs.py` · **TAKEN 2026-12-21 queue wave**
- [ ] **The packaged build's start script still warns "NekoBooru has NO authentication"; say that accounts exist and what 0.0.0.0 exposes** · packaging · `build-binary.bat` · **TAKEN 2026-12-21 queue wave**
