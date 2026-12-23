# Uploads and imports - open queue

Uploads, URL and yt-dlp downloads, one-click site imports, the browser
extension's import flows, and importing from booru search. Rows: one line and a
pointer (`- [ ] **what** · area · evidence · status`); claim with
`**TAKEN <date> <who>**` before starting; the landing commit deletes the row.
Where a row and its evidence disagree, the evidence wins.

## Open

- [ ] **Shared boorus, stage 3: the extension shows the boorus saved on the account and can add and import from another NekoBooru's public page** · shared boorus, section 6 of [shared-boorus-plan.md](../shared-boorus-plan.md); after stage 2 · `browser-extension/site-import/`, `browser-extension/background/background.js` · **TAKEN 2026-12-22 W4-extension**
- [ ] **A big upload is one long request, and saving with AI tagging answers only when the tagging is done; CDNs cut off both (often at 100 MB and about 100 s); target: files sent in pieces that can be resumed, and tagging after saving with progress, in the web app, extension and phone** · hosting behind a CDN · `api/uploads.uploadFile`, `uploads/routes/files.py`, `library/posts._store_new_post` · **TAKEN 2026-12-22 W4-uploads+W4-web+W4-extension**
- [ ] **A post keeps the upload's random name, so an export has no original file names; target: keep the name the file came with** · uploads · `uploads/routes/files._save_upload`, `library/posts._store_new_post` · **TAKEN 2026-12-22 W4-uploads**
- [ ] **The extension's version still is that from before the server library; target: raise it with the next release** · extension · `browser-extension/manifest.json` (4.8.8) · **TAKEN 2026-12-22 W4-extension**
- [ ] **The extension's site import does not retry a 503 `server_busy`: its error has no status; target: `refusal()` keeps the status, `isThrottled` knows the code, waits `retryAfter` and names NekoBooru as the busy one, as the web queue does (`9ba0d63`): one rule for both** · extension · `browser-extension/site-import/site-import.js` · **TAKEN 2026-12-22 W4-extension**
- [ ] **An upload job waiting for a slot says it is downloading, and cancelling it only works once it gets one; target: it says it waits and ends at once** · uploads · `file_jobs.py`, `clip_jobs.py`, `FairSlots.turn(on_wait=)` · **TAKEN 2026-12-22 W4-uploads**
- [ ] **A Fediverse job fails when the cache is on another disk than the data; target: `shutil.move`** · uploads · `file_jobs.run_fediverse` (`source_path.replace`), found by reading · **TAKEN 2026-12-22 W4-uploads**
- [ ] **Finished optimiser jobs stay in memory until a restart; target: they are forgotten after an hour** · library · `library/optimize._jobs` · **TAKEN 2026-12-22 W4-uploads**
- [ ] **The image has no JavaScript runtime, which newer yt-dlp may want for YouTube; target: try it, add one if needed** · hosting · `Dockerfile` · UNCLAIMED
