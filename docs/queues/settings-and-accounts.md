# Settings and accounts - open queue

The Settings page, login and accounts, the admin Users page, library sharing,
API tokens, instance-wide admin switches. Rows: one line and a pointer
(`- [ ] **what** · area · evidence · status`); claim with
`**TAKEN <date> <who>**` before starting; the landing commit deletes the row.
Where a row and its evidence disagree, the evidence wins.

## Open

- [ ] **Deleting an alias that an excluded tag was merged into closes the public booru without a word; target: it asks, as deleting the tag does** · shared boorus · `tags/router.delete_alias`, `tags/lookup.booru_closed_without` · **TAKEN 2026-12-22 W5-boorus**
- [ ] **Admins are not told that boorus wait for the list; target: counted in the notices, like reports** · shared boorus · `system/routes/notices.py` · **TAKEN 2026-12-22 W5-boorus**
