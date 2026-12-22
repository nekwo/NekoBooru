# Settings and accounts - open queue

The Settings page, login and accounts, the admin Users page, library sharing,
API tokens, instance-wide admin switches. Rows: one line and a pointer
(`- [ ] **what** · area · evidence · status`); claim with
`**TAKEN <date> <who>**` before starting; the landing commit deletes the row.
Where a row and its evidence disagree, the evidence wins.

## Open

- [ ] **Passwords can be guessed without limit, and each check (PBKDF2, 600k rounds) runs on the event loop, so guessing also stalls everyone; target: slow down and then refuse repeated failures per account and per address (the real one behind a trusted proxy), and check passwords in a worker thread** · hosting, before opening to others · `accounts/router._authenticate` (`login`, `token_login`), `auth.verify_password` · UNCLAIMED
- [ ] **Whoever reaches a new server first becomes its admin; target: when it is not bound to loopback, ask for a setup code that only the server's log shows (or an env var sets)** · hosting, before opening to others · `accounts/router.bootstrap_admin` · UNCLAIMED
- [ ] **The sign-in cookie is only marked Secure when `NEKO_SESSION_COOKIE_SECURE` is set, and nothing says so; target: mark it by itself when the browser came over HTTPS (also through a trusted proxy), plain HTTP at home keeps working** · hosting, before opening to others · `accounts/router._set_session_cookie`, `config.session_cookie_secure` · UNCLAIMED
- [ ] **No storage limit per account: one can fill the disk for all; target: an optional limit (none by default) set on the admin Users page, checked before a file is stored, with the space used shown to its owner** · hosting, before many join · `library/posts.create_post`, `models/user.py` · UNCLAIMED
- [ ] **Booru browsing is on or off for the whole server; target: let the admin allow it per account, as every request shares one address and one set of keys** · hosting, before many join · `accounts/booru_access.booru_search_allowed` · UNCLAIMED
- [ ] **No way to report a post in a shared library, or for the admin to take one down; the owner decides the rules first** · hosting, before many join · `library/routes/access.py`, admin Users page · UNCLAIMED
