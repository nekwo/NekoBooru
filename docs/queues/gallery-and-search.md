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
- [ ] **Pictures can only come from the server itself; target: an optional image CDN, off by default and then exactly as today. When an address and a key are set, posts carry links to the CDN, signed and valid for a limited time; the server checks the signature instead of the sign-in and tells the CDN to keep a file no longer than its link lives, so any CDN that fetches from the server works. Everyone who may see a file gets the same link, so copies are shared. Ending a share takes effect when the links run out: the setting must say so. Web app canvas and `fetch` uses need CORS headers, and the extension reads `/api/media/posts/` out of links** · hosting, when busy · `Post.to_dict`, `routes/posts_media.py`, `post/usePostPageSearch.js`, `browser-extension/picker/picker.js` · UNCLAIMED
- [ ] **About ten modules open pictures straight from the disk; target: one storage door in `media`, with the local folder as the default and object storage (S3 and alike) as an option; FFmpeg and the taggers get a temporary local copy** · hosting, when busy, after the image CDN · `settings.posts_dir` / `thumbs_dir` users, `library/stored_files.py` · UNCLAIMED
- [ ] **An app update that changes the phone's database format empties it, changes not yet synced included; target: real migrations, and never dropping the outbox** · android · `NekoDatabase` (`fallbackToDestructiveMigration`), `PendingChangeEntity` · UNCLAIMED
- [ ] **The phone's offline search cannot find a post by its file's MD5, as the server does not send it; target: `md5` in the synced post, a column for it (after the migrations row), and the server's rule in `hashCondition`** · android · `Post.to_dict`, `PostDto`, `PostEntity`, `LibrarySearch.hashCondition` · UNCLAIMED
- [ ] **The phone never removes the thumbnail and original of a deleted post: clean-up only looks at visible posts; target: delete both once the deletion is pulled** · android · `RetentionManager.run` (`allVisible`), `PostDao.markDeleted` · UNCLAIMED
