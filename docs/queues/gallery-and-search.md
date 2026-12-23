# Gallery and search - open queue

The home gallery, library search, the post page's display, and browsing other
boorus. Rows: one line and a pointer (`- [ ] **what** · area · evidence · status`);
claim with `**TAKEN <date> <who>**` before starting; the landing commit deletes
the row. Where a row and its evidence disagree, the evidence wins.

## Open
- [ ] **Signing in to another account or server keeps the old library, sync cursor and queue: the new one is pulled from the old cursor and gets the old one's changes; target: a store per account, or a warning and a fresh start** · android · `SettingsViewModel.login`/`logout`, `SyncStateEntity` · **TAKEN 2026-12-23 S5-phone**
- [ ] **In a network without internet the phone does not sync in the background, though the server is reachable (seen: job held back by CONNECTIVITY); target: a constraint that a home network meets** · android · `SyncScheduler.networkConstraint` · **TAKEN 2026-12-23 S5-phone**
- [ ] **An edit, favourite or pool that the server answers with `error` is sent again at every sync without a word; target: stop when the post is gone, and say so** · android · `SyncPush.push` · **TAKEN 2026-12-23 S5-phone**
- [ ] **A download into the user's folder that breaks off leaves half a file, and the next try makes another; target: remove it** · android · `RetentionManager.ensureDownloaded` · **TAKEN 2026-12-23 S5-phone**
- [ ] **"Last synced" in the gallery stays old after a sync from another screen; `refreshStatus()` is never called. The default address and README also say port 8000, the server uses 8772** · android · `GalleryViewModel`, `AppSettings.DEFAULT_SERVER_URL` · **TAKEN 2026-12-23 S5-phone**
- [ ] **Edit Tags saves the list it opened with, so tags the AI added meanwhile are removed; target: save only what the person added or took off** · post page · `post/usePostPageTagEditor.js` (fd2f7dc) · **TAKEN 2026-12-23 S3-clients**
- [ ] **"Search it" on a saved booru, or any address with `?sources=`, becomes the permanent choice, so the own library is gone from Posts afterwards; target: an address counts for that view only, ticks in the picker are kept** · booru search · `explore/searchOn.js`, `boorus/search/remoteSources.js` `fromRoute` · **TAKEN 2026-12-23 S3-clients**
- [ ] **`-cat OR dog` now means "not cat, and dog"; target: OR's normal meaning, with the gallery's rating boxes sent apart from the text** · search · `library/query.py` (6df4294), `queryTerms.js`, the phone's `LibrarySearch` · **TAKEN 2026-12-23 S4-library+S5-phone+S3-clients**
- [ ] **Changing a rating box on page 2 keeps `?page=2` in the address, so Next shows page 1's posts; target: clear it as `onPerPageChange` does** · gallery · `gallery/usePostBrowser.js` `onSafetyChange` · **TAKEN 2026-12-23 S3-clients**
- [ ] **The Pools page shows the newest 20 pools and no pager, and a failed load reads "No pools yet"; target: `Pagination` and an error state** · pools · `pools/PoolsView.vue` · **TAKEN 2026-12-23 S3-clients**
- [ ] **The menu bar is hidden at 1370 px and below, so on many laptops; target: 1280 again, with tighter links** · header · `app/AppHeader.vue` (536e75e) · **TAKEN 2026-12-23 S3-clients**
- [ ] **The banner for a server that is down names port 8772 and a closed page of API docs to everyone; target: say it does not answer and is tried again** · header · `app/BackendStatus.vue`, `api/request.js` `transportError` · **TAKEN 2026-12-23 S3-clients**
- [ ] **Applying to another server's list of boorus and telling others that a server moved were built before a second server exists; target (owner's yes, 2026-12-23): freeze them: their controls are hidden, their code and answers stay, nothing is built on them until somebody needs it** · shared boorus · `publishing/directory.py`, `publishing/moved.py`, `boorus/listed.py`, `boorus/moved.py`, their screens, `docs/shared-boorus-plan.md` · **TAKEN 2026-12-23 S3-clients**
- [ ] **Edit Tags and the AI preview read a post's tags and then send the whole list, so a tag added between those two requests is still lost; target: `PUT /api/posts/{id}` and `auto-tags/apply` take what to add and what to remove, with categories and display names** · posts · `library/routes/posts.py` `update_post`, `ai/post_tagging.py` `apply_post`, `tags/tagChanges.js` · **TAKEN 2026-12-23 S4-library+S1-ai+S3-clients**
- [ ] **Deleting or editing more than about 32,700 selected posts at once fails with 500 "too many SQL variables"; target: work in batches** · batch tools · `library/routes/posts.py` bulk-delete, bulk-update · **TAKEN 2026-12-23 S4-library**
