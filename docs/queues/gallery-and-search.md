# Gallery and search - open queue

The home gallery, library search, the post page's display, and browsing other
boorus. Rows: one line and a pointer (`- [ ] **what** · area · evidence · status`);
claim with `**TAKEN <date> <who>**` before starting; the landing commit deletes
the row. Where a row and its evidence disagree, the evidence wins.

## Open
- [ ] **Replacing a post's file changes its sha256 but logs no delete for the old one, so a synced device keeps the old post beside the new one; log it as a tag rename does** · sync · `_post_update` in `backend/app/services/sync.py` · **TAKEN 2026-12-21 queue wave**
- [ ] **Hash backfill status shows any account the whole instance's counts; count only the caller's libraries (and scope or admin-gate the job)** · library · `count_missing` in `backend/app/library/similarity.py`, `get_similarity_backfill` in `backend/app/library/routes/posts.py` · **TAKEN 2026-12-21 queue wave**
- [ ] **A pool still lists and counts deleted posts, whose links answer 404** · pools · `get_pool` in `backend/app/library/routes/pools.py`, `Pool.to_dict` in `backend/app/models/pool.py` · **TAKEN 2026-12-21 queue wave**
- [ ] **`search_posts(eager_load=True)` is used only by tests; drop the parameter and the eager branch** · search · `backend/app/library/search.py`, `list_posts` in `backend/app/library/routes/posts.py` · **TAKEN 2026-12-21 queue wave**
- [ ] **`/api/stats` and `/api/settings/stats` have no caller; remove both and `getStats`** · library · `backend/app/library/routes/stats.py`, `frontend/src/api/posts.js` · **TAKEN 2026-12-21 queue wave**
- [ ] **The server lets `OR` join filters as well as tags, but the Android offline search and the booru query translation still join tags only; follow the server** · search · `GalleryViewModel.filter` in `android/app/src/main/java/com/nekobooru/app/ui/GalleryViewModel.kt`, `queryTranslation.js` in `frontend/src`, `backend/app/library/search.py` · **TAKEN 2026-12-21 queue wave**
