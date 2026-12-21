# Tagging and AI - open queue

Auto-tagging models and jobs, tag categories, aliases, implications, bulk tag
edits. Rows: one line and a pointer (`- [ ] **what** · area · evidence · status`);
claim with `**TAKEN <date> <who>**` before starting; the landing commit deletes
the row. Where a row and its evidence disagree, the evidence wins.

## Open

- [ ] **Tag merges and renames are not logged for the posts they touch: sync clients only see the tag rows change (and a rename never logs the old name as deleted), so log an upsert per affected post and a delete for the old name** · tags/sync · `_merge_tag` and `alias_tag` in `backend/app/services/tagging.py` move `post_tags` with Core statements, which the ORM listeners in `backend/app/services/sync.py` do not see · **TAKEN 2026-12-21 L1-todos**
