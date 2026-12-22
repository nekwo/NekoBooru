# Uploads and imports - open queue

Uploads, URL and yt-dlp downloads, one-click site imports, the browser
extension's import flows, and importing from booru search. Rows: one line and a
pointer (`- [ ] **what** · area · evidence · status`); claim with
`**TAKEN <date> <who>**` before starting; the landing commit deletes the row.
Where a row and its evidence disagree, the evidence wins.

## Open

- [ ] **Shared boorus, stage 3: the extension shows the boorus saved on the account and can add and import from another NekoBooru's public page** · shared boorus, section 6 of [shared-boorus-plan.md](../shared-boorus-plan.md); after stage 2 · `browser-extension/site-import/`, `browser-extension/background/background.js` · UNCLAIMED
- [ ] **A big upload is one long request, and saving with AI tagging answers only when the tagging is done; CDNs cut off both (often at 100 MB and about 100 s); target: files sent in pieces that can be resumed, and tagging after saving with progress, in the web app, extension and phone** · hosting behind a CDN · `api/uploads.uploadFile`, `uploads/routes/files.py`, `library/posts._store_new_post` · UNCLAIMED
- [ ] **Direct imports, Pixiv conversion, the optimizer and GIF copies take no fair turn, so one account can still fill the machine; target: they use the shared slots** · hosting, before many join · `uploads/routes/imports.py`, `library/optimize.start_job`, `uploads/turns.py` · **TAKEN 2026-12-22 W3-packaging**
- [ ] **A post keeps the upload's random name, so an export has no original file names; target: keep the name the file came with** · uploads · `uploads/routes/files._save_upload`, `library/posts._store_new_post` · UNCLAIMED
- [ ] **The extension's version still is that from before the server library; target: raise it with the next release** · extension · `browser-extension/manifest.json` (4.8.8) · UNCLAIMED
