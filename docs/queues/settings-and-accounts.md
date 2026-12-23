# Settings and accounts - open queue

The Settings page, login and accounts, the admin Users page, library sharing,
API tokens, instance-wide admin switches. Rows: one line and a pointer
(`- [ ] **what** · area · evidence · status`); claim with
`**TAKEN <date> <who>**` before starting; the landing commit deletes the row.
Where a row and its evidence disagree, the evidence wins.

## Open

- [ ] **An excluded tag the library does not have is kept by name only; if that name becomes an alias, deleting the alias shows the target's posts to visitors without a word; target: it asks too** · shared boorus · publishing/visibility._excluded, tags/lookup.booru_closed_without_alias · **TAKEN 2026-12-22 W6-library**
- [ ] **A contributor who adds a file again that an admin deleted from the server library erases the deleted post for good, with its tags and comments; keep it restorable, or refuse the file** · library · refuse_known_file, store_file in library/posts.py · **TAKEN 2026-12-22 W6-library**
- [ ] **Posts an admin deleted from the server library count for the contributor's space, who can no longer free it (since b7341a2); do not count them** · accounts · storage_used in accounts/storage.py · **TAKEN 2026-12-22 W6-library**
- [ ] **Comments and notes do not say who wrote them, so an export leaves out one's own comments in the server library; add an author** · models · models/comment.py, note.py, library/export.py · **TAKEN 2026-12-22 W6-library**
