# Settings and accounts - open queue

The Settings page, login and accounts, the admin Users page, library sharing,
API tokens, instance-wide admin switches. Rows: one line and a pointer
(`- [ ] **what** · area · evidence · status`); claim with
`**TAKEN <date> <who>**` before starting; the landing commit deletes the row.
Where a row and its evidence disagree, the evidence wins.

## Open

- [ ] **Any account can change server-wide settings: data folder, migration, server settings, yt-dlp update, AI runtime install and restart need only `get_current_user`; decide which are admin-only and use `get_current_admin`** · accounts · `backend/app/routers/settings.py`, `backend/app/routers/runtime.py` · **OWNER DECISION** (confirmed 2026-12-21: a non-admin really can). Recommended admin-only: PUT `/settings/{server,data-dir,ytdlp}`, POST `/settings/{migrate,ytdlp/update}`, POST and DELETE `/settings/ytdlp-cookies`, POST `/runtime/{restart,ai/install,ai/cancel-install}`, PUT `/updates/settings`, and under `/auto-tags` the token and credential writes, model download and delete, and PUT `/settings`; hide those cards from non-admins. The extension options page also writes `/auto-tags/settings`
- [ ] **Tag counts inflated by past sync edits stay wrong: recount `usage_count` from `post_tags` once** · sync/tags · `Tag.usage_count`; cause fixed in `b645e2f` · UNCLAIMED
