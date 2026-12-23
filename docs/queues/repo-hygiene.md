# Repository hygiene - open queue

The repository itself: the test suites and their known failures, gates, the
build and `frontend/dist`, packaging, docs, the 800-line file ceiling, shared
frontend/backend plumbing, dev tooling, and dead code. Rows: one line and a
pointer (`- [ ] **what** · area · evidence · status`); claim with
`**TAKEN <date> <who>**` before starting; the landing commit deletes the row.
Where a row and its evidence disagree, the evidence wins.

## Open
- [ ] **The web tests need a parse5 override and a Node flag because the dev PC has Node 20.17; target: Node 22.12 or later there, the version named in README, a current jsdom, and both workarounds removed** · hosting · `frontend/package.json` `overrides`, `frontend/vite.config.js` `REQUIRE_MODULES`, `d9e7af9` · UNCLAIMED
- [ ] **Each release's APK is signed with a key made anew in CI, so by the workflow it cannot be installed over the last one: people must uninstall, which loses changes not yet synced; target: one kept signing key (owner: a repository secret)** · android · `.github/workflows/release.yml` "Generate the debug-style signing key" · UNCLAIMED
- [ ] **CI runs none of the phone app's device tests; target: run them on an emulator** · android · `.github/workflows/tests.yml`, `DatabaseUpgradeTest`, `SyncTest` · **TAKEN 2026-12-23 S2-server**
- [ ] **Making the Gradle wrapper leaves `gradlew` and `gradlew.bat` changed and a Gradle daemon running; target: make only the jar, with `--no-daemon`** · android · `android/build-apk.ps1`, `build-apk.bat` · **TAKEN 2026-12-23 S5-phone**
- [ ] **GitHub runs none of the test suites, and tests skip in silence when FFmpeg or `cryptography` is missing; target: one workflow for the server, web, extension and the phone's unit tests, where a skip for a missing tool fails** · tests · `.github/workflows/`, `tests/` `skipUnless` · **TAKEN 2026-12-23 S2-server**
- [ ] **There are no upgrade notes from 4.7.0 and the server still calls itself 4.7.0; target: one page of what changed for people who upgrade, and a raised version** · releases · `core/version.py`, sweep 2026-12-23 · **TAKEN 2026-12-23 lead**
- [ ] **Where releases come from is not decided: the hosting guide, the examples and the update check name `m0nnnna`, which the owner's account cannot publish to and which has no image; target: the owner decides, then one commit changes them** · releases · `docs/hosting.md`, `docs/hosting/`, `system/app_updates.py` · UNCLAIMED
- [ ] **Object storage and the image CDN were never run against a real provider, while the docs say any storage that speaks S3 works; target (owner's yes, 2026-12-23): "experimental, not tried on a real provider" in the docs, the README and where the app shows them** · docs · `docs/object-storage-and-cdn.md`, `docs/hosting.md`, README, Settings · **TAKEN 2026-12-23 lead+S3-clients**
- [ ] **Seven tests fail without numpy or huggingface_hub, which the base install lacks; target: they need neither, or skip through `tests/needed_tools.py`** · tests · `test_auto_tags_runtime.py`, `test_auto_tags_api_models.py`, `test_performance_paths.py` · **TAKEN 2026-12-23 S2-server**
