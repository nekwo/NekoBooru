# Gallery and search - open queue

The home gallery, library search, the post page's display, and browsing other
boorus. Rows: one line and a pointer (`- [ ] **what** · area · evidence · status`);
claim with `**TAKEN <date> <who>**` before starting; the landing commit deletes
the row. Where a row and its evidence disagree, the evidence wins.

## Open

- [ ] **A remade thumbnail keeps its address, so browsers may show the old one for a day; put a version in thumbUrl and serve it immutable** · serving · `Post.to_dict`, `upright_sizes._apply`, `posts_media._THUMBNAIL_CACHE` · **TAKEN 2026-12-22 main session**
- [ ] **Each step of an async query is its own thread trip (about 7 per session); move hot small reads such as `/me`, comments and autocomplete to one trip like `accounts/lookup_db.in_lookup_session`** · serving · `accounts/lookup_db.py`, `accounts/router.me` · **TAKEN 2026-12-22 main session**
- [ ] **hash:/md5: searches read every post's row (100+ ms); match sha256/md5 through their indexes first and scan filename/source only when needed** · library · `query.apply_filter` · **TAKEN 2026-12-22 main session**
- [ ] **A full garbage collection over the ~150k objects loaded at startup takes ~160 ms and may stall requests; test `gc.freeze()` after startup on a quiet machine** · startup · `main.lifespan` · **TAKEN 2026-12-22 main session**
- [ ] **Holding an arrow key sends four requests per post passed, so the last post's full picture waits about 1.5 s behind them (its thumbnail shows at once); target: ask the server only about the post stopped at** · web app · `PostView.showPost`, `usePostNeighbors`, `CommentSection` · **TAKEN 2026-12-22 main session**
- [ ] **The booru adapters (46 KB) download with the home grid even for users who may not browse boorus; target: load them when a booru is ticked, without delaying the library cards** · web app · `useHomeBooruSearch`, `useHomeImport` · **TAKEN 2026-12-22 main session**
- [ ] **A failed library search (500) is read as results, so the grid gets `undefined` instead of an error state** · web app · `usePostBrowser.fetchPosts` · **TAKEN 2026-12-22 main session**
