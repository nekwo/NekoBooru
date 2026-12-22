# Settings and accounts - open queue

The Settings page, login and accounts, the admin Users page, library sharing,
API tokens, instance-wide admin switches. Rows: one line and a pointer
(`- [ ] **what** · area · evidence · status`); claim with
`**TAKEN <date> <who>**` before starting; the landing commit deletes the row.
Where a row and its evidence disagree, the evidence wins.

## Open

- [ ] **Shared boorus, stage 1: publish part of a library, or the server library, as a booru anyone can look at in a browser; off by default for the server and for each account** · shared boorus, sections 4.1 to 4.3 and 5 of [shared-boorus-plan.md](../shared-boorus-plan.md); open to the internet only after the rows marked "before opening to others" · new `publishing` package, public API, public page, settings card · **TAKEN 2026-12-22 W3-publishing+W3-web**
- [ ] **Shared boorus, stage 4: invite someone on another server to look at a whole library, and take it back; one server switch, for the admin, off by default** · shared boorus, "Invites" in section 4.4 of [shared-boorus-plan.md](../shared-boorus-plan.md); after stages 1 and 2 · new `booru_grants` · UNCLAIMED
- [ ] **Deleted posts keep their files for good and do not count towards the storage limit, so uploading and deleting in turn fills the disk, and a full server can only be emptied by deleting accounts; an admin cannot take down a post its owner has already deleted either; target: files of posts deleted some days ago are removed when the admin turns that on (off by default, as it also removes what was deleted before), the mark for sync stays, the person is told, and an admin can take down a deleted post** · hosting, before many join · `library/editing.delete_posts`, `library/take_down.py`, `accounts/storage.storage_used`, `account/diskRoom.js`, `settings/SettingsAbout.vue` · UNCLAIMED
- [ ] **Tag suggestions, tag-name lookups and online matches ask boorus for accounts without the booru tick; target: the tick covers them** · hosting · `tags/router.py`, `library/routes/posts.get_post_online_matches` · UNCLAIMED
