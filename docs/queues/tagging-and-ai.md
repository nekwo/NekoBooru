# Tagging and AI - open queue

Auto-tagging models and jobs, tag categories, aliases, implications, bulk tag
edits. Rows: one line and a pointer (`- [ ] **what** · area · evidence · status`);
claim with `**TAKEN <date> <who>**` before starting; the landing commit deletes
the row. Where a row and its evidence disagree, the evidence wins.

## Open

- [ ] **Deleting a tag is not logged for the posts that carried it, so sync clients keep it on them; log them before the delete** · tags/sync · `delete_tag` in `backend/app/routers/tags.py`, `log_posts_with_tag` in `backend/app/services/tagging.py` · UNCLAIMED
