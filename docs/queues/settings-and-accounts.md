# Settings and accounts - open queue

The Settings page, login and accounts, the admin Users page, library sharing,
API tokens, instance-wide admin switches. Rows: one line and a pointer
(`- [ ] **what** · area · evidence · status`); claim with
`**TAKEN <date> <who>**` before starting; the landing commit deletes the row.
Where a row and its evidence disagree, the evidence wins.

## Open

- [ ] **Tag counts inflated by past sync edits stay wrong: recount `usage_count` from `post_tags` once** · sync/tags · `Tag.usage_count`; cause fixed in `b645e2f` · **TAKEN 2026-12-21 L-browse**
- [ ] **Two shared defaults can still be changed by any account: the browser extension defaults and the AI model defaults apply to everyone; decide whether they become admin-only or per account** · accounts · `update_extension_settings`, `update_ai_model_defaults` in `backend/app/routers/settings.py` · UNCLAIMED
- [ ] **Any account can load or unload AI models on the shared GPU; make both admin-only or state why not** · ai/accounts · `load_one_auto_tag_model`, `unload_one_auto_tag_model` in `backend/app/ai/routes/auto_tags.py` · UNCLAIMED
- [ ] **Regular accounts are sent and shown the server's folder paths; decide whether they become admin-only** · accounts · `get_settings` in `backend/app/routers/settings.py`, `frontend/src/components/settings/SettingsAbout.vue` · UNCLAIMED
