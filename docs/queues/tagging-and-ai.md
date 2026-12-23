# Tagging and AI - open queue

Auto-tagging models and jobs, tag categories, aliases, implications, bulk tag
edits. Rows: one line and a pointer (`- [ ] **what** · area · evidence · status`);
claim with `**TAKEN <date> <who>**` before starting; the landing commit deletes
the row. Where a row and its evidence disagree, the evidence wins.

## Open
- [ ] **Settings shows "Installed" without a button when the AI packages are older than this release asks for; target: the profiles answer says so (`_requirements_version()` against the receipt) and the page offers "Update AI software"** · AI packages · `backend/app/ai/runtime_installer.py`, `frontend/src/settings/ai/SettingsAiStart.vue` · UNCLAIMED
- [ ] **Qwen and Whisper count as downloaded once `config.json` is there, so the job says "completed" while weights still arrive; target: their weight files in `requiredFiles`** · AI models · `registry.py` `MODEL_REGISTRY`, `downloads.py` `_reconcile_download_job_locked` (seen 2026-12-23: completed at 0.2 of 1.3 MB) · UNCLAIMED
- [ ] **The GPU requirement files cannot be installed on Windows with Python 3.10 (`onnxruntime-gpu==1.26.0` starts at 3.11), while README and `install-ai.*` promise 3.10+; target: ask for 3.11 there** · AI packages · `backend/requirements-tagger.txt`, `requirements-tagger-legacy.txt` · UNCLAIMED
- [ ] **torch is pinned to 2.11.0, CVE-2025-3000 is fixed in 2.13; target: newer pins for cu128 and cu126 where Pascal still works, or a note why not** · AI packages · `backend/requirements-tagger*.txt` · UNCLAIMED
- [ ] **Models are fetched from each repo's `main`, so a changed repo reaches every new download; target: a pinned `revision` per `MODEL_REGISTRY` row** · AI models · `downloads.py` `_run_model_download_job` · UNCLAIMED
