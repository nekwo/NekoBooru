# Gallery and search - open queue

The home gallery, library search, the post page's display, and browsing other
boorus. Rows: one line and a pointer (`- [ ] **what** · area · evidence · status`);
claim with `**TAKEN <date> <who>**` before starting; the landing commit deletes
the row. Where a row and its evidence disagree, the evidence wins.

## Open

- [ ] **An app update that changes the phone's database format empties it, changes not yet synced included; target: real migrations, and never dropping the outbox** · android · `NekoDatabase` (`fallbackToDestructiveMigration`), `PendingChangeEntity` · UNCLAIMED
- [ ] **The phone's offline search cannot find a post by its file's MD5, as the server does not send it; target: `md5` in the synced post, a column for it (after the migrations row), and the server's rule in `hashCondition`** · android · `Post.to_dict`, `PostDto`, `PostEntity`, `LibrarySearch.hashCondition` · UNCLAIMED
- [ ] **The phone never removes the thumbnail and original of a deleted post: clean-up only looks at visible posts; target: delete both once the deletion is pulled** · android · `RetentionManager.run` (`allVisible`), `PostDao.markDeleted` · UNCLAIMED
- [ ] **Saved boorus added before the server's key was kept do not follow a move; target: learn the key once when the booru next answers** · shared boorus · boorus/saved.answer_of, saved_boorus.public_key · UNCLAIMED
- [ ] **Another server that redirects to a malformed address may cause a 500 (read in the code, not tried); target: "does not answer"** · shared boorus · boorus/other_servers._send, httpx.InvalidURL is no HTTPError · UNCLAIMED
