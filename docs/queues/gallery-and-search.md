# Gallery and search - open queue

The home gallery, library search, the post page's display, and browsing other
boorus. Rows: one line and a pointer (`- [ ] **what** · area · evidence · status`);
claim with `**TAKEN <date> <who>**` before starting; the landing commit deletes
the row. Where a row and its evidence disagree, the evidence wins.

## Open

- [ ] **An app update that changes the phone's database format empties it, changes not yet synced included; target: real migrations, and never dropping the outbox** · android · `NekoDatabase` (`fallbackToDestructiveMigration`), `PendingChangeEntity` · UNCLAIMED
- [ ] **The phone's offline search cannot find a post by its file's MD5, as the server does not send it; target: `md5` in the synced post, a column for it (after the migrations row), and the server's rule in `hashCondition`** · android · `Post.to_dict`, `PostDto`, `PostEntity`, `LibrarySearch.hashCondition` · UNCLAIMED
- [ ] **The phone never removes the thumbnail and original of a deleted post: clean-up only looks at visible posts; target: delete both once the deletion is pulled** · android · `RetentionManager.run` (`allVisible`), `PostDao.markDeleted` · UNCLAIMED
- [ ] **Shared boorus, stage 2: add a booru by link, then search, view and import from it in the web app; saved on the account, asked through our own server** · shared boorus, section 4.4 of [shared-boorus-plan.md](../shared-boorus-plan.md); after stages 0 and 1 and "Two accounts cannot have the same picture" (uploads queue) · new `saved_boorus`, `boorus`, new `explore` screen · **TAKEN 2026-12-22 W4-boorus+W4-web**
- [ ] **Shared boorus, stage 5: find boorus to add; each server's own list that others apply to with a signed application, server keys, and boorus shown by those you added** · shared boorus, sections 4.8 and 7 of [shared-boorus-plan.md](../shared-boorus-plan.md); after stage 2; adds the `cryptography` package · new `directory_entries`, `explore` screen · **TAKEN 2026-12-22 W4-boorus+W4-web**
- [ ] **Shared boorus, stage 6: follow a search on a booru and see what is new, checked about once an hour, never pushed** · shared boorus, section 7 of [shared-boorus-plan.md](../shared-boorus-plan.md); after stage 2 · `boorus`, `explore` screen · **TAKEN 2026-12-22 W4-boorus+W4-web**
- [ ] **A server killed between sending a file to the object storage and saving its post leaves the file there for good, as does a removal the storage refused; target: a sweep that removes stored files no post has** · hosting · `library/posts.store_file`, `removing.remove_unused_file` · **TAKEN 2026-12-22 W4-uploads**
- [ ] **With object storage and no CDN every thumbnail is a request to the storage; target: keep recent thumbnails on the server's disk, within a limit** · hosting, when busy · `media/object_storage.small_answer` · **TAKEN 2026-12-22 W4-uploads**
- [ ] **A signed-in search matches its words against the tags of every account, so it slows as accounts join; target: only the libraries it may see, as for visitors** · hosting · `library/search._matching_tag_ids` · **TAKEN 2026-12-22 W4-boorus**
- [ ] **Only the home grid asks again when CDN links ran out; an open post, pools, statistics and the inspector keep dead links** · web · `PostGrid.vue` retry · **TAKEN 2026-12-22 W4-web**
