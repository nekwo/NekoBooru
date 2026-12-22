# Tagging and AI - open queue

Auto-tagging models and jobs, tag categories, aliases, implications, bulk tag
edits. Rows: one line and a pointer (`- [ ] **what** · area · evidence · status`);
claim with `**TAKEN <date> <who>**` before starting; the landing commit deletes
the row. Where a row and its evidence disagree, the evidence wins.

## Open

- [ ] **Deleting a tag is not logged for the posts that carried it, so sync clients keep it on them; log them before the delete** · tags/sync · `delete_tag` in `backend/app/routers/tags.py`, `log_posts_with_tag` in `backend/app/services/tagging.py` · UNCLAIMED
- [ ] **Saving settings cuts the default semantic prompt: it is longer than the 4,000 characters the cleaner keeps, so the end of its tag list is lost; raise the limit or shorten the prompt** · tagging · `_clean_semantic_prompt`, `DEFAULT_SEMANTIC_PROMPT` in `backend/app/services/auto_tagger/semantic.py` · UNCLAIMED
- [ ] **The old single-model download has no UI caller; remove the endpoint, `download_model` and the client method** · tagging · `POST /api/auto-tags/model/download` in `backend/app/routers/auto_tags.py`, `downloadAutoTagModel` in `frontend/src/api/autoTags.js` · UNCLAIMED
- [ ] **Video tagging reads a clip's length with its own ffprobe call; use `get_video_info` from `app.media`** · tagging · `_probe_duration` in `backend/app/services/auto_tagger/media_io.py` · UNCLAIMED
