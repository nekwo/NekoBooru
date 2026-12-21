# Gallery and search - open queue

The home gallery, library search, the post page's display, and browsing other
boorus. Rows: one line and a pointer (`- [ ] **what** · area · evidence · status`);
claim with `**TAKEN <date> <who>**` before starting; the landing commit deletes
the row. Where a row and its evidence disagree, the evidence wins.

## Open

- [ ] **Posts created by sync have no `phash`, so similar and duplicate search miss them until a manual backfill; compute it as `create_post` does** · sync, similarity · `backend/app/routers/sync.py` `_apply_post` · **TAKEN 2026-12-21 L1-todos**
- [ ] **Optimize previews are served without a login: the random id in the link is the only check; require the post's owner** · post page · `backend/app/routers/posts_optimize.py` `/posts/optimize-previews/{preview_id}` · **TAKEN 2026-12-21 L1-todos**
