# Uploads and imports - open queue

Uploads, URL and yt-dlp downloads, one-click site imports, the browser
extension's import flows, and importing from booru search. Rows: one line and a
pointer (`- [ ] **what** · area · evidence · status`); claim with
`**TAKEN <date> <who>**` before starting; the landing commit deletes the row.
Where a row and its evidence disagree, the evidence wins.

## Open

- [ ] **Shared boorus, stage 3: the extension shows the boorus saved on the account and can add and import from another NekoBooru's public page** · shared boorus, section 6 of [shared-boorus-plan.md](../shared-boorus-plan.md); after stage 2 · `browser-extension/site-import/`, `browser-extension/background/background.js` · UNCLAIMED
- [ ] **A big upload is one long request, and saving with AI tagging answers only when the tagging is done; CDNs cut off both (often at 100 MB and about 100 s); target: files sent in pieces that can be resumed, and tagging after saving with progress, in the web app, extension and phone** · hosting behind a CDN · `api/uploads.uploadFile`, `uploads/routes/files.py`, `library/posts._store_new_post` · UNCLAIMED
- [ ] **One failure ends the hourly clean-up of old uploads until the next start; target: record it and try again next hour** · hosting · `uploads/job_state.cleanup_loop` · **TAKEN 2026-12-22 W2-library**
- [ ] **Importing a booru post that only a shared library has tries to edit that post, which is refused; target: such a hit counts as "shared", and importing makes your own copy** · sharing · `useImportQueue.js` `lookupExisting`, `mergeInto`; `boorus/in_library.py` · **TAKEN 2026-12-22 W2-library+W2-webupload**
- [ ] **Direct imports, Pixiv conversion, the optimizer and GIF copies take no fair turn, so one account can still fill the machine; target: they use the shared slots** · hosting, before many join · `uploads/routes/imports.py`, `library/optimize.start_job`, `uploads/turns.py` · UNCLAIMED
