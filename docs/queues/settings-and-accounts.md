# Settings and accounts - open queue

The Settings page, login and accounts, the admin Users page, library sharing,
API tokens, instance-wide admin switches. Rows: one line and a pointer
(`- [ ] **what** · area · evidence · status`); claim with
`**TAKEN <date> <who>**` before starting; the landing commit deletes the row.
Where a row and its evidence disagree, the evidence wins.

## Open
- [ ] **`POST /api/updates/check` lets any account rewrite the saved update status; gate it to admins** · settings · `backend/app/routers/updates.py` · **TAKEN 2026-12-21 queue wave**
