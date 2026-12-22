# Tagging and AI - open queue

Auto-tagging models and jobs, tag categories, aliases, implications, bulk tag
edits. Rows: one line and a pointer (`- [ ] **what** · area · evidence · status`);
claim with `**TAKEN <date> <who>**` before starting; the landing commit deletes
the row. Where a row and its evidence disagree, the evidence wins.

## Open

- [ ] **Saving settings cuts the default semantic prompt: it is longer than the 4,000 characters the cleaner keeps, so the end of its tag list is lost; raise the limit or shorten the prompt** · tagging · `_clean_semantic_prompt`, `DEFAULT_SEMANTIC_PROMPT` in `backend/app/ai/auto_tagger/semantic.py` · **TAKEN 2026-12-21 L-ai**
- [ ] **The old single-model download has no UI caller; remove the endpoint, `download_model` and the client method** · tagging · `POST /api/auto-tags/model/download` in `backend/app/ai/routes/auto_tags.py`, `downloadAutoTagModel` in `frontend/src/api/autoTags.js` · **TAKEN 2026-12-21 L-ai**
- [ ] **Video tagging reads a clip's length with its own ffprobe call; use `get_video_info` from `app.media`** · tagging · `_probe_duration` in `backend/app/ai/auto_tagger/media_io.py` · **TAKEN 2026-12-21 L-ai**
- [ ] **Series lookup has its own Safebooru client and tag-type parser, which breaks on an answer with one post; use the shared one in `dapi.py`** · tagging · `_safebooru_modal_copyright`, `_parse_tag_types` in `backend/app/boorus/copyrights.py` · **TAKEN 2026-12-21 L-ai**
- [ ] **`seed_tag_implications.py` is an older copy of the series lookup; make it call `copyright_for_character`** · tagging · `seed_tag_implications.py`, `backend/app/boorus/copyrights.py` · **TAKEN 2026-12-21 L-ai**
- [ ] **`seed_tag_implications.py` ignores owners: it creates tags without one and links tags across accounts; work on one account's library at a time** · tagging · `main`, `tag_id_for`, `copyright_category_id` in `seed_tag_implications.py` · **TAKEN 2026-12-21 L-ai**
- [ ] **A typed tag's display name has two rules: the Tags page keeps apostrophes, typing the tag on a post drops them; keep one rule** · tagging · `_stored_name` in `backend/app/tags/router.py`, `qualified_display_name` in `backend/app/core/tag_names.py` · **TAKEN 2026-12-21 L-browse**
