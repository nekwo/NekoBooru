# Gallery and search - open queue

The home gallery, library search, the post page's display, and browsing other
boorus. Rows: one line and a pointer (`- [ ] **what** · area · evidence · status`);
claim with `**TAKEN <date> <who>**` before starting; the landing commit deletes
the row. Where a row and its evidence disagree, the evidence wins.

## Open

- [ ] **Pictures can only come from the server itself; target: an optional image CDN, off by default and then exactly as today. When an address and a key are set, posts carry links to the CDN, signed and valid for a limited time; the server checks the signature instead of the sign-in and tells the CDN to keep a file no longer than its link lives, so any CDN that fetches from the server works. Everyone who may see a file gets the same link, so copies are shared. Ending a share takes effect when the links run out: the setting must say so. Web app canvas and `fetch` uses need CORS headers, and the extension reads `/api/media/posts/` out of links** · hosting, when busy · `Post.to_dict`, `routes/posts_media.py`, `post/usePostPageSearch.js`, `browser-extension/picker/picker.js` · UNCLAIMED
- [ ] **About ten modules open pictures straight from the disk; target: one storage door in `media`, with the local folder as the default and object storage (S3 and alike) as an option; FFmpeg and the taggers get a temporary local copy** · hosting, when busy, after the image CDN · `settings.posts_dir` / `thumbs_dir` users, `library/stored_files.py` · UNCLAIMED
- [ ] **An app update that changes the phone's database format empties it, changes not yet synced included; target: real migrations, and never dropping the outbox** · android · `NekoDatabase` (`fallbackToDestructiveMigration`), `PendingChangeEntity` · UNCLAIMED
- [ ] **The phone's offline search cannot find a post by its file's MD5, as the server does not send it; target: `md5` in the synced post, a column for it (after the migrations row), and the server's rule in `hashCondition`** · android · `Post.to_dict`, `PostDto`, `PostEntity`, `LibrarySearch.hashCondition` · UNCLAIMED
- [ ] **The phone never removes the thumbnail and original of a deleted post: clean-up only looks at visible posts; target: delete both once the deletion is pulled** · android · `RetentionManager.run` (`allVisible`), `PostDao.markDeleted` · UNCLAIMED
- [ ] **Pressing Post Comment twice before the first is saved posts the comment twice; disable the button while saving** · web app · `CommentSection.addComment` · UNCLAIMED
- [ ] **A comment typed but not sent stays in the box when stepping to another post, and would be posted there; keep a draft per post** · web app · `CommentSection.vue` `newComment` · UNCLAIMED
