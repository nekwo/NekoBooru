# Gallery and search - open queue

The home gallery, library search, the post page's display, and browsing other
boorus. Rows: one line and a pointer (`- [ ] **what** · area · evidence · status`);
claim with `**TAKEN <date> <who>**` before starting; the landing commit deletes
the row. Where a row and its evidence disagree, the evidence wins.

## Open
- [ ] **Signing in to another account or server keeps the old library, sync cursor and queue: the new one is pulled from the old cursor and gets the old one's changes; target: a store per account, or a warning and a fresh start** · android · `SettingsViewModel.login`/`logout`, `SyncStateEntity` · UNCLAIMED
- [ ] **In a network without internet the phone does not sync in the background, though the server is reachable (seen: job held back by CONNECTIVITY); target: a constraint that a home network meets** · android · `SyncScheduler.networkConstraint` · UNCLAIMED
- [ ] **An edit, favourite or pool that the server answers with `error` is sent again at every sync without a word; target: stop when the post is gone, and say so** · android · `SyncPush.push` · UNCLAIMED
- [ ] **A download into the user's folder that breaks off leaves half a file, and the next try makes another; target: remove it** · android · `RetentionManager.ensureDownloaded` · UNCLAIMED
- [ ] **"Last synced" in the gallery stays old after a sync from another screen; `refreshStatus()` is never called. The default address and README also say port 8000, the server uses 8772** · android · `GalleryViewModel`, `AppSettings.DEFAULT_SERVER_URL` · UNCLAIMED
