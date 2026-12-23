# Tagging and AI - open queue

Auto-tagging models and jobs, tag categories, aliases, implications, bulk tag
edits. Rows: one line and a pointer (`- [ ] **what** · area · evidence · status`);
claim with `**TAKEN <date> <who>**` before starting; the landing commit deletes
the row. Where a row and its evidence disagree, the evidence wins.

## Open
- [ ] **torch stays at 2.11.0 with CVE-2025-3000 (`torch.jit.script`, never called here): it is the last with cu128, and cu130 needs a CUDA 13 onnxruntime-gpu and other DLL names; the owner decides whether to move to CUDA 13, tried on a real card; Pascal alone could take 2.14.1+cu126 (built with sm_61)** · AI packages · `backend/requirements-tagger*.txt`, `local_models/runtime.py` · OWNER: wait (2026-12-23)
- [ ] **Ten small tagging jobs of one account push out every older job copy; the owner decides what is kept: ten as now, also the newest of each of the last 7 days, or ten per account (more disk)** · backup · `core/backup.py` `_KEEP` · **TAKEN 2026-12-23 orchestrator**
