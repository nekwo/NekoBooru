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
- [ ] **A bulk tagging job writes back the whole tag list it read earlier, on Apply and on a live run, so what somebody changed meanwhile is lost; target: the rule of the later queue (`_add_to_post`): read again under the write lock, only add, leave out what was taken off** · bulk tagging · `ai/jobs.py` `analyze_and_maybe_apply` and applying suggestions, `ai/tag_later.py` (sweep 2026-12-23) · **TAKEN 2026-12-23 S1-ai**
- [ ] **The tags that models may not add (`highres`, `watermark` and others) are also taken off a post that had them; target: only the models' tags are filtered** · bulk tagging · `auto_tagger/results.py` `merge_with_existing` · **TAKEN 2026-12-23 S1-ai**
- [ ] **A tagging job makes no backup when another made one within the hour, so going back loses other people's work; target: a copy before every job that changes many posts, still counted apart** · backup · `core/backup.py` `backup_before_job` (fbe6e1f) · **TAKEN 2026-12-23 S1-ai**
- [ ] **With three models or more, one that says "unsafe" is outvoted to "safe", and one explicit frame of a video does not count, while ratings decide what a public booru shows; target (the owner's answer): any "unsafe" verdict makes it at least "sketchy"** · ratings · `auto_tagger/sensitivity.py` `safety_from_models`, `safety_from_frames` (ba4ddf1), `docs/auto-library-tagging-plan.md` · **TAKEN 2026-12-23 S1-ai**
- [ ] **When the tagging worker is off for a moment, every waiting post fails for good; target: the queue waits when no model can run, and a post fails only for its own error** · later tagging · `ai/tag_later.py` (65918cb) · UNCLAIMED
- [ ] **The estimate of a tagging job crashes above 32,766 posts (`too many SQL variables`); target: count in SQL** · bulk tagging · `ai/jobs.py` estimate, `library/lookup.py` `among` · UNCLAIMED
