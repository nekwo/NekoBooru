# Repository hygiene - open queue

The repository itself: the test suites and their known failures, gates, the
build and `frontend/dist`, packaging, docs, the 800-line file ceiling, shared
frontend/backend plumbing, dev tooling, and dead code. Rows: one line and a
pointer (`- [ ] **what** · area · evidence · status`); claim with
`**TAKEN <date> <who>**` before starting; the landing commit deletes the row.
Where a row and its evidence disagree, the evidence wins.

## Open
- [ ] **The web tests need a parse5 override and a Node flag because the dev PC has Node 20.17; target: Node 22.12 or later there, the version named in README, a current jsdom, and both workarounds removed** · hosting · `frontend/package.json` `overrides`, `frontend/vite.config.js` `REQUIRE_MODULES`, `d9e7af9` · **TAKEN 2026-12-23 orchestrator**
- [ ] **Each release's APK is signed with a key made anew in CI, so by the workflow it cannot be installed over the last one: people must uninstall, which loses changes not yet synced; target: one kept signing key (owner: a repository secret)** · android · `.github/workflows/release.yml` "Generate the debug-style signing key" · **TAKEN 2026-12-23 orchestrator**
- [ ] **Where releases come from is not decided: the hosting guide, the examples and the update check name `m0nnnna`, which the owner's account cannot publish to and which has no image; target: the owner decides, then one commit changes them** · releases · `docs/hosting.md`, `docs/hosting/`, `system/app_updates.py` · **TAKEN 2026-12-23 orchestrator**
- [ ] **`test_url_upload` hung once on a busy Windows PC: its ThreadingHTTPServer waited for ever in `Thread.start`, so the `shutdown` clean-up never returned; target: a hang ends as a failure** · tests · `tests/test_url_upload.py`, seen once, not in two reruns · **TAKEN 2026-12-23 orchestrator**
