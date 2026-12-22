# Gallery and search - open queue

The home gallery, library search, the post page's display, and browsing other
boorus. Rows: one line and a pointer (`- [ ] **what** · area · evidence · status`);
claim with `**TAKEN <date> <who>**` before starting; the landing commit deletes
the row. Where a row and its evidence disagree, the evidence wins.

## Open
- [ ] **Two OR groups in one query (`a OR b c OR d`) are sent to Danbooru and e621 as one pool of `~` terms, which finds more than the library does and is not reported; use the sites' bracketed groups or report it** · search · `translateQuery` in `frontend/src/remote/queryTranslation.js` · UNCLAIMED
- [ ] **Danbooru's two-term limit can cut an OR group in half (`solo a OR b` sends `solo ~a`), which requires `a`; cut or keep a group whole** · search · term budget in `translateQuery`, `frontend/src/remote/queryTranslation.js` · UNCLAIMED
- [ ] **`-a OR b` joins `b` to the negated term, although the comment says a negated term stands alone; decide which is meant and match it in Android's `LibrarySearch.kt` and `queryTranslation.js`** · search · `build_conditions` in `backend/app/library/search.py` · UNCLAIMED
- [ ] **The Stats page shows only the main database file, so a library whose recent writes are still in the `-wal` file reads as 4 KB; add the `-wal` size** · stats · `database_size` in `backend/app/library/stats.py` · UNCLAIMED
