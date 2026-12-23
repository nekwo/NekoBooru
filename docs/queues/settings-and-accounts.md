# Settings and accounts - open queue

The Settings page, login and accounts, the admin Users page, library sharing,
API tokens, instance-wide admin switches. Rows: one line and a pointer
(`- [ ] **what** · area · evidence · status`); claim with
`**TAKEN <date> <who>**` before starting; the landing commit deletes the row.
Where a row and its evidence disagree, the evidence wins.

## Open

- [ ] **Shared boorus, stage 4: invite someone on another server to look at a whole library, and take it back; one server switch, for the admin, off by default** · shared boorus, "Invites" in section 4.4 of [shared-boorus-plan.md](../shared-boorus-plan.md); after stages 1 and 2 · new `booru_grants` · **TAKEN 2026-12-22 W4-boorus+W4-web**
- [ ] **Deleted posts keep their files for good and do not count towards the storage limit, so uploading and deleting in turn fills the disk, and a full server can only be emptied by deleting accounts; an admin cannot take down a post its owner has already deleted either; target: files of posts deleted some days ago are removed when the admin turns that on (off by default, as it also removes what was deleted before), the mark for sync stays, the person is told, and an admin can take down a deleted post** · hosting, before many join · `library/editing.delete_posts`, `library/take_down.py`, `accounts/storage.storage_used`, `account/diskRoom.js`, `settings/SettingsAbout.vue` · **TAKEN 2026-12-22 W4-uploads+W4-web**
- [ ] **Tag suggestions, tag-name lookups and online matches ask boorus for accounts without the booru tick; target: the tick covers them** · hosting · `tags/router.py`, `library/routes/posts.get_post_online_matches` · **TAKEN 2026-12-22 W4-boorus**
- [ ] **An admin who removes or blocks a post leaves its copy for visitors in the cache for up to an hour, though nobody can reach it; target: it goes with the file** · shared boorus · `library/stored_files.remove_file`, `publishing/copies.py` · **TAKEN 2026-12-22 W4-boorus**
- [ ] **Deleting a tag that a public booru excludes hides all its posts without a word; target: the Tags page and the booru card say so** · shared boorus · `publishing/visibility.py`, `tags/router.delete_tag` · **TAKEN 2026-12-22 W4-boorus+W4-web**
- [ ] **Making the name of a deleted tag an alias lets out the posts that carried it, when a public booru excluded that tag; target: an alias says when it was made or which tag it replaced, and the rule compares that** · shared boorus · `publishing/visibility._still_there`, `models/tag.TagAlias`, `tags/aliases.alias_tag` · **TAKEN 2026-12-22 W4-boorus**
- [ ] **Two hand-made copy buttons; target: `CopyField` from `ui`** · web · `AdminSignUp.vue`, `useSettingsRuntime.js` · **TAKEN 2026-12-22 W4-web**
- [ ] **The Tags screen lists shared libraries' tags, which answer 404 when edited; target: mark them or leave them out** · web · `TagsView.vue` · **TAKEN 2026-12-22 W4-web**
- [ ] **README says nothing about public boorus and the image CDN** · docs · `README.md` · **TAKEN 2026-12-22 W4-web**
