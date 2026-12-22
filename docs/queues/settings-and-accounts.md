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
- [ ] **Nothing shows whose post it is once a library is shared, and results cannot be limited to one library; target: posts carry their owner's name when it is not you, a mark on cards and the post page, and a choice of "mine", one shared library or all in the home search** · sharing, stage A of [shared-boorus-plan.md](../shared-boorus-plan.md) · `Post.to_dict` (no owner), `accounts/sharing.py`, `posts/PostCard.vue`, `gallery/usePostBrowser.js` · UNCLAIMED
- [ ] **Edit, delete, tag, pool and comment controls are offered on posts someone only shares with you, and the server then refuses; target: the post says whether you may change it, and what cannot work is not shown or says why, in the post page and the batch tools** · sharing, stage A, with the row above · `post/PostView.vue`, `PostToolsSection.vue`, `CommentSection.vue`, `gallery/BatchTools.vue` · UNCLAIMED
- [ ] **No library everyone on a server shares; target: the admin picks one account whose library every account sees, new ones included, off by default; then chosen accounts may add to it** · sharing, stages B and C, section 4.5 of the plan; C waits for "Two accounts cannot have the same picture" (uploads queue) · `accounts/sharing._owners_sharing_with`, `models/user.py` · UNCLAIMED
- [ ] **No way to have everyone on a server share what they upload; target: an admin setting, off by default, that puts every new upload and import of a standard account into the server library; earlier posts stay private, people are told before they upload, and the phone shows what it added there** · sharing, stage D, section 4.5 of the plan; after the server library with contributors (the row above) · `library/posts.create_post`, `system/routes/settings.py`, `settings/parts/settingsIndex.js`, `sync/push.py` · UNCLAIMED
