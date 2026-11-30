# Repository hygiene - open queue

The repository itself: the test suites and their known failures, gates, the
build and `frontend/dist`, packaging, docs, the 800-line file ceiling, shared
frontend/backend plumbing, dev tooling, and dead code. Rows: one line and a
pointer (`- [ ] **what** · area · evidence · status`); claim with
`**TAKEN <date> <who>**` before starting; the landing commit deletes the row.
Where a row and its evidence disagree, the evidence wins.

## Open

- [ ] **The backend suite can write the owner's real `config/settings.json`: `Settings.config_file` is fixed at first import of `app.config`, so a test module that imports `app.*` at module level (before any setUpClass sets `NEKO_CONFIG_FILE`) binds every later test class to the real config. Target: `config_file`/`config_dir` resolve from `NEKO_*` at call time like `data_dir`, or the suite fails fast when they point outside a temp dir** · tests, backend/app/config.py · `Settings.set_derived_paths` vs the `data_dir` property; tests/test_media_tools_path.py imported `app.services.media` at module level in 5b9361d and two full runs rewrote the real settings file (fixed in the next commit) · UNCLAIMED
