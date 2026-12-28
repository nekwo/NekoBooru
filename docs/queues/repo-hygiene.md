# Repository hygiene - open queue

The repository itself: the test suites and their known failures, gates, the
build and `frontend/dist`, packaging, docs, the 800-line file ceiling, shared
frontend/backend plumbing, dev tooling, and dead code. Rows: one line and a
pointer (`- [ ] **what** · area · evidence · status`); claim with
`**TAKEN <date> <who>**` before starting; the landing commit deletes the row.
Where a row and its evidence disagree, the evidence wins.

## Open
- [ ] **PyInstaller run with an old `build-venv`, without the pip step of `build-binary.bat`, makes an app that lacks a requirement (seen with `cryptography`); target: the build stops when one is missing** · packaging · `nekobooru.spec`, `build-binary.bat` · UNCLAIMED
- [ ] **`test_leaving` fails when `test_sign_in` runs before it in one process, because the sign-in limiter stays tripped (429); target: a test class starts with a fresh limiter, so any order passes** · tests · `python -m unittest test_sign_in test_leaving` fails 4 on `6a0f23c9`; the usual alphabetical order hides it · UNCLAIMED
