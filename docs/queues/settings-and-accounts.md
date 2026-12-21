# Settings and accounts - open queue

The Settings page, login and accounts, the admin Users page, library sharing,
API tokens, instance-wide admin switches. Rows: one line and a pointer
(`- [ ] **what** · area · evidence · status`); claim with
`**TAKEN <date> <who>**` before starting; the landing commit deletes the row.
Where a row and its evidence disagree, the evidence wins.

## Open

- [ ] **Editing a post's tags through sync inflates tag counts: `_merge_post_metadata` deletes the tag links without lowering `usage_count`, then adding the tags raises it; use `replace_tags_for_post`, with a test** · sync · `backend/app/routers/sync.py` `_merge_post_metadata` · **TAKEN 2026-12-21 L1-todos**
- [ ] **Any account can change server-wide settings: data folder, migration, server settings, yt-dlp update, AI runtime install and restart need only `get_current_user`; decide which are admin-only and use `get_current_admin`** · accounts · `backend/app/routers/settings.py`, `backend/app/routers/runtime.py` · **TAKEN 2026-12-21 L1-todos**
