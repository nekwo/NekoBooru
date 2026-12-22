# Gallery and search - open queue

The home gallery, library search, the post page's display, and browsing other
boorus. Rows: one line and a pointer (`- [ ] **what** · area · evidence · status`);
claim with `**TAKEN <date> <who>**` before starting; the landing commit deletes
the row. Where a row and its evidence disagree, the evidence wins.

## Open

- [ ] **A bare MD5 or `hash:<md5>` in the search box does not match a post's stored MD5, only `md5:` does; target: 32 digits match it too** · library · `query._searched_hash`, `posts_with_hash` (17e3fdc) · **TAKEN 2026-12-22 main session**
- [ ] **`GET /posts/{id}/notes` still takes several thread trips on every post opened; read it like comments** · serving · `library/routes/notes.py`, `access.check_visible_post` (34c7cb9) · **TAKEN 2026-12-22 main session**
- [ ] **The phone keeps a cached thumbnail by sha alone, so one made again never replaces it; compare the `?v=` of thumbUrl** · android · `RetentionManager.cacheThumbnails`, `PostThumb` (7ad0249) · **TAKEN 2026-12-22 main session**
- [ ] **A comment saved after stepping to another post is added to that post's list on screen; add it only if its post is still shown** · web app · `CommentSection.addComment` · **TAKEN 2026-12-22 main session**
- [ ] **Holding an arrow key past the grid's loaded page still asks the server about every post, as neither the post nor its neighbour is known; target: fetch the next page of results ahead** · web app · `PostView.showPost`, `usePostNeighbors.showNeighbors` · **TAKEN 2026-12-22 main session**
- [ ] **The interleaved feed says "No posts found" when every ticked booru failed; show the failure instead** · web app · `BooruResults.vue` `.feed-empty` · **TAKEN 2026-12-22 main session**
