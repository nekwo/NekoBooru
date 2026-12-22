# Tagging and AI - open queue

Auto-tagging models and jobs, tag categories, aliases, implications, bulk tag
edits. Rows: one line and a pointer (`- [ ] **what** · area · evidence · status`);
claim with `**TAKEN <date> <who>**` before starting; the landing commit deletes
the row. Where a row and its evidence disagree, the evidence wins.

## Open

- [ ] **The server library's tags, aliases and pools can only be looked after through the API; target: the Tags screen and pool dialogs let an admin choose that library** · sharing · `library=server` in `tags/router.py` and `routes/pools.py`, `accounts/sharing.library_to_manage` · **TAKEN 2026-12-22 W3-web**
