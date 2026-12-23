# Settings and accounts - open queue

The Settings page, login and accounts, the admin Users page, library sharing,
API tokens, instance-wide admin switches. Rows: one line and a pointer
(`- [ ] **what** · area · evidence · status`); claim with
`**TAKEN <date> <who>**` before starting; the landing commit deletes the row.
Where a row and its evidence disagree, the evidence wins.

## Open
- [ ] **The admin log leaves out the server's network address, yt-dlp updates and the extension's defaults; target: log them** · admin · `system/routes/settings.py` · UNCLAIMED **TAKEN 2026-12-23 S7-server**
- [ ] **Logging out on the phone, or cancelling a login there, leaves its token valid on the server; target: revoke it, which needs its id or a "revoke this token" route** · android, accounts · `SignIn.signOut`, `SettingsViewModel.cancelLogin`, `POST /api/auth/token-login` · UNCLAIMED **TAKEN 2026-12-23 S6-phone**
