# Gallery and search - open queue

The home gallery, library search, the post page's display, and browsing other
boorus. Rows: one line and a pointer (`- [ ] **what** · area · evidence · status`);
claim with `**TAKEN <date> <who>**` before starting; the landing commit deletes
the row. Where a row and its evidence disagree, the evidence wins.

## Open

- [ ] **An app update that changes the phone's database format empties it, changes not yet synced included; target: real migrations, and never dropping the outbox** · android · `NekoDatabase` (`fallbackToDestructiveMigration`), `PendingChangeEntity` · UNCLAIMED
- [ ] **The phone's offline search cannot find a post by its file's MD5, as the server does not send it; target: `md5` in the synced post, a column for it (after the migrations row), and the server's rule in `hashCondition`** · android · `Post.to_dict`, `PostDto`, `PostEntity`, `LibrarySearch.hashCondition` · UNCLAIMED
- [ ] **The phone never removes the thumbnail and original of a deleted post: clean-up only looks at visible posts; target: delete both once the deletion is pulled** · android · `RetentionManager.run` (`allVisible`), `PostDao.markDeleted` · UNCLAIMED
- [ ] **A listed booru that closes, or whose server stays away, stays on the list unmarked; target: looked at now and then, and marked** · shared boorus · `publishing/directory.py` · **TAKEN 2026-12-22 W5-boorus**
- [ ] **A booru that moves to another address is a stranger there; target: a message signed with the known key moves list entries and saved boorus (plan 4.8)** · shared boorus · `publishing/directory.py`, `boorus/saved.py` · UNCLAIMED
- [ ] **`hash:` and `md5:` look for a hash in the stored random name, not in the name the file came with; target: search `originalName` too, only for who may change the post** · search · `library/query.posts_with_hash` · **TAKEN 2026-12-22 W5-uploads**
- [ ] **A booru marked "listed" is only in GET /api/public/v1/boorus: show this server's own listed boorus under Find more** · boorus · backend/app/boorus/finding.py find_boorus · **TAKEN 2026-12-22 W5-boorus**
