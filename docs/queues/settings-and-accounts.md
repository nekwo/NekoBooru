# Settings and accounts - open queue

The Settings page, login and accounts, the admin Users page, library sharing,
API tokens, instance-wide admin switches. Rows: one line and a pointer
(`- [ ] **what** · area · evidence · status`); claim with
`**TAKEN <date> <who>**` before starting; the landing commit deletes the row.
Where a row and its evidence disagree, the evidence wins.

## Open
- [ ] **A packaged app with local AI starts its AI worker while the app is away: `start_packaged_ai_worker()` runs after `wait_for_previous_copy()` and waits for the worker's health up to 20 times (0.25 s plus up to 1 s each) before the server starts; target: start it without waiting, or wait after the server answers** · restart · `backend/nekobooru.py` `main`, `start_packaged_ai_worker` (read, not measured) · **TAKEN 2026-12-23 orchestrator**
- [ ] **When a packaged app's next copy cannot load, or cannot copy the database, its reason is lost: `_start_next` sends its output to DEVNULL and logging is set up only after `wait_for_previous_copy()`; target: it is in the app's log, where the page's "its log may say why" sends people** · restart · `backend/nekobooru.py` `_start_next`, `configure_packaged_logging` · **TAKEN 2026-12-23 orchestrator**
- [ ] **How long the packaged app takes to restart is not measured, and `app/quick_load.py` has not run in a real build, only from source; target: both checked in a build (there it should only raise the priority and pause garbage collection)** · restart · `backend/nekobooru.py` `quick_load()` · **TAKEN 2026-12-23 orchestrator**
