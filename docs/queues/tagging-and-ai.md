# Tagging and AI - open queue

Auto-tagging models and jobs, tag categories, aliases, implications, bulk tag
edits. Rows: one line and a pointer (`- [ ] **what** · area · evidence · status`);
claim with `**TAKEN <date> <who>**` before starting; the landing commit deletes
the row. Where a row and its evidence disagree, the evidence wins.

## Open

- [ ] **A remote worker's answer drops the readable tag names; add `displayNames` to it and read it when present** · tagging · `result_to_json`, `_tag_media_remote` in `backend/app/ai/auto_tagger/dispatch.py` · **TAKEN 2026-12-21 queue wave**
- [ ] **The series lookup remembers a failed request as "no series" until restart, tries every spelling while the site is down, and ignores the shared cooldown** · tagging · `copyright_for_character`, `_danbooru_related` in `backend/app/boorus/copyrights.py` · **TAKEN 2026-12-21 queue wave**
- [ ] **Cancelling an AI runtime install ends as "failed", and a second install can start while the first is stopping** · tagging · `cancel_install`, `start_install` in `backend/app/ai/runtime_installer.py` · **TAKEN 2026-12-21 queue wave**
- [ ] **The web app has two hand-written default semantic prompts that differ from the server's; serve the default and use it** · tagging · `defaultSemanticPrompt` in `frontend/src/composables/useSettingsAutoTag.js` and `useBatchAiTagging.js`, `DEFAULT_SEMANTIC_PROMPT` in `core.py` · **TAKEN 2026-12-21 queue wave**
- [ ] **The main server's check of its remote worker sends the worker token to `/api/auto-tags/status`, which only takes a login, so a working worker shows as unreachable; give the worker a status answer behind the worker token** · tagging · `_remote_worker_status` in `backend/app/ai/auto_tagger/models.py`, `get_auto_tag_status` in `backend/app/ai/routes/auto_tags.py`; found by reading · **TAKEN 2026-12-21 queue wave**
- [ ] **Inheriting tags from similar posts compares every hash on the event loop; do it in SQLite as `find_similar` does** · tagging · `_inherit_tags_from_similar` in `backend/app/ai/jobs.py` · **TAKEN 2026-12-21 queue wave**
- [ ] **Booru imports send a display name for emoticons (`>:d`), which relabels the different tag `:d`; follow `qualified_display_name`** · imports · `booruDisplayName` in `browser-extension/booru-import-rules.js` · **TAKEN 2026-12-21 queue wave**
- [ ] **A tagger worker without a token accepts `/api/auto-tags/infer` from anyone who reaches it when it is bound to loopback behind a proxy, and reads a file of any size; require a token whenever the caller is not this machine, and cap the upload** · tagging · `_require_worker_token`, `infer_media` in `backend/app/ai/routes/auto_tags.py` · **TAKEN 2026-12-21 queue wave**
- [ ] **Any account can hold the one bulk-tagging slot for the whole server, and read the worker address in `/api/auto-tags/settings`; queue jobs per account and show the address to admins only** · tagging · `create_auto_tag_job` in `backend/app/ai/routes/auto_tags.py` · **TAKEN 2026-12-21 queue wave**
