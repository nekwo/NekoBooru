# Settings and accounts - open queue

The Settings page, login and accounts, the admin Users page, library sharing,
API tokens, instance-wide admin switches. Rows: one line and a pointer
(`- [ ] **what** · area · evidence · status`); claim with
`**TAKEN <date> <who>**` before starting; the landing commit deletes the row.
Where a row and its evidence disagree, the evidence wins.

## Open
- [ ] **A packaged next copy that hangs instead of failing is given up after 120 s, but only its outer process is stopped, so the inner one stays until it ends by itself; target: both are stopped** · restart · `backend/app/system/restart.py` `_stop_when_ready` (`following.kill()`; seen in a build before the next copy left its reason, which removes the usual cause) · UNCLAIMED
