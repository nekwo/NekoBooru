# Gallery and search - open queue

The home gallery, library search, the post page's display, and browsing other
boorus. Rows: one line and a pointer (`- [ ] **what** · area · evidence · status`);
claim with `**TAKEN <date> <who>**` before starting; the landing commit deletes
the row. Where a row and its evidence disagree, the evidence wins.

## Open
- [ ] **Saving an optimized copy as a new post builds the storage path by hand and keeps an existing file; give it the same storage call as every other post** · post optimizer · `backend/app/library/routes/posts_optimize.py`, `move_to_storage` in `backend/app/media/storage.py`; do it with the single owner for post creation · **TAKEN 2026-12-21 L-create**
