# Gallery and search - open queue

The home gallery, library search, the post page's display, and browsing other
boorus. Rows: one line and a pointer (`- [ ] **what** · area · evidence · status`);
claim with `**TAKEN <date> <who>**` before starting; the landing commit deletes
the row. Where a row and its evidence disagree, the evidence wins.

## Open
- [ ] **Replacing a post's file changes its sha256 but logs no delete for the old one, so a synced device keeps the old post beside the new one; log it as a tag rename does** · sync · `_post_update` in `backend/app/services/sync.py` · UNCLAIMED
- [ ] **Downloading a video as GIF runs FFmpeg in the async endpoint and holds up every other request; run it in a thread** · post media · `serve_post_media` in `backend/app/library/routes/posts_media.py` · UNCLAIMED
