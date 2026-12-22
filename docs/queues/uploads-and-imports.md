# Uploads and imports - open queue

Uploads, URL and yt-dlp downloads, one-click site imports, the browser
extension's import flows, and importing from booru search. Rows: one line and a
pointer (`- [ ] **what** · area · evidence · status`); claim with
`**TAKEN <date> <who>**` before starting; the landing commit deletes the row.
Where a row and its evidence disagree, the evidence wins.

## Open

- [ ] **Two accounts cannot have the same picture: the second upload is refused, which also tells that someone here has it; target: a file belongs to each library that adds it (unique per owner, not server-wide), stored once and removed with its last post; phone sync, media access and duplicate checks follow** · hosting, before opening to others · `models/post.py` `Post.sha256`, `library/posts.refuse_known_file`, `routes/posts_media._media_post` · **TAKEN 2026-12-22 W1-files**
- [ ] **One account can take every download and conversion slot; target: share them fairly between accounts and limit how many unfinished uploads each may have** · hosting, before many join · `uploads/job_state.network_slots`, `transcode_slots`, `create_job` · **TAKEN 2026-12-22 W1-files**
- [ ] **Shared boorus, stage 3: the extension shows the boorus saved on the account and can add and import from another NekoBooru's public page** · shared boorus, section 6 of [shared-boorus-plan.md](../shared-boorus-plan.md); after stage 2 · `browser-extension/site-import/`, `browser-extension/background/background.js` · UNCLAIMED
- [ ] **An upload is judged by its name only: a web page called `.png` becomes a post; target: a file must really be the picture or video its type says, with limits on pixels, length and streams before anything decodes it, and FFmpeg held to a time and memory limit; refused in plain words** · hosting, before opening to others · `uploads/routes/files._save_upload`, `library/stored_files.inspect_file`, `media/probe.py` · **TAKEN 2026-12-22 W1-files**
- [ ] **A big upload is one long request, and saving with AI tagging answers only when the tagging is done; CDNs cut off both (often at 100 MB and about 100 s); target: files sent in pieces that can be resumed, and tagging after saving with progress, in the web app, extension and phone** · hosting behind a CDN · `api/uploads.uploadFile`, `uploads/routes/files.py`, `library/posts._store_new_post` · UNCLAIMED
- [ ] **One failure ends the hourly clean-up of old uploads until the next start; target: record it and try again next hour** · hosting · `uploads/job_state.cleanup_loop` · UNCLAIMED
