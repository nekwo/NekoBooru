# Tagging and AI - open queue

Auto-tagging models and jobs, tag categories, aliases, implications, bulk tag
edits. Rows: one line and a pointer (`- [ ] **what** · area · evidence · status`);
claim with `**TAKEN <date> <who>**` before starting; the landing commit deletes
the row. Where a row and its evidence disagree, the evidence wins.

## Open
- [ ] **A worker that answers but refuses the token or is too old shows as "Unreachable (...)"; word those two cases apart from no connection** · tagging · `remoteWorkerSummary` in `frontend/src/composables/useSettingsAutoTag.js`, `_remote_worker_status` in `backend/app/ai/auto_tagger/models.py` · **TAKEN 2026-12-22 L1**
