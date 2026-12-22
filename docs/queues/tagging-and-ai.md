# Tagging and AI - open queue

Auto-tagging models and jobs, tag categories, aliases, implications, bulk tag
edits. Rows: one line and a pointer (`- [ ] **what** · area · evidence · status`);
claim with `**TAKEN <date> <who>**` before starting; the landing commit deletes
the row. Where a row and its evidence disagree, the evidence wins.

## Open

- [ ] **A typed tag's display name has two rules: the Tags page keeps apostrophes, typing the tag on a post drops them; keep one rule** · tagging · `_stored_name` in `backend/app/tags/router.py`, `qualified_display_name` in `backend/app/core/tag_names.py` · **TAKEN 2026-12-21 L-browse**
- [ ] **A remote worker's answer drops the readable tag names; add `displayNames` to it and read it when present** · tagging · `result_to_json`, `_tag_media_remote` in `backend/app/ai/auto_tagger/dispatch.py` · UNCLAIMED
- [ ] **The series lookup remembers a failed request as "no series" until restart, tries every spelling while the site is down, and ignores the shared cooldown** · tagging · `copyright_for_character`, `_danbooru_related` in `backend/app/boorus/copyrights.py` · UNCLAIMED
- [ ] **Cancelling an AI runtime install ends as "failed", and a second install can start while the first is stopping** · tagging · `cancel_install`, `start_install` in `backend/app/ai/runtime_installer.py` · UNCLAIMED
- [ ] **The web app has two hand-written default semantic prompts that differ from the server's; serve the default and use it** · tagging · `defaultSemanticPrompt` in `frontend/src/composables/useSettingsAutoTag.js` and `useBatchAiTagging.js`, `DEFAULT_SEMANTIC_PROMPT` in `core.py` · UNCLAIMED
- [ ] **The main server's check of its remote worker sends the worker token to `/api/auto-tags/status`, which only takes a login, so a working worker shows as unreachable; give the worker a status answer behind the worker token** · tagging · `_remote_worker_status` in `backend/app/ai/auto_tagger/models.py`, `get_auto_tag_status` in `backend/app/ai/routes/auto_tags.py`; found by reading · UNCLAIMED
