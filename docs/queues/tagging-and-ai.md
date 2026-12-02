# Tagging and AI - open queue

Auto-tagging models and jobs, tag categories, aliases, implications, bulk tag
edits. Rows: one line and a pointer (`- [ ] **what** · area · evidence · status`);
claim with `**TAKEN <date> <who>**` before starting; the landing commit deletes
the row. Where a row and its evidence disagree, the evidence wins.

## Open
- [ ] **Old libraries hold tags stored with their punctuation (`k-on!`, `fate_(series)`) beside the flattened one; library search cannot match them and tag implications keep adding them to posts. Merge each into its flattened twin, moving posts and implications and keeping the spelling as the twin's display name** · tags · `backend/app/services/tagging.py` `_merge_tag`, `process_tags_for_post` · UNCLAIMED
