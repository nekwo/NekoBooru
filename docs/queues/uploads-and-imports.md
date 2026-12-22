# Uploads and imports - open queue

Uploads, URL and yt-dlp downloads, one-click site imports, the browser
extension's import flows, and importing from booru search. Rows: one line and a
pointer (`- [ ] **what** · area · evidence · status`); claim with
`**TAKEN <date> <who>**` before starting; the landing commit deletes the row.
Where a row and its evidence disagree, the evidence wins.

## Open

- [ ] **Two accounts cannot have the same picture: the second upload is refused, which also tells that someone here has it; target: a file belongs to each library that adds it (unique per owner, not server-wide), stored once and removed with its last post; phone sync, media access and duplicate checks follow** · hosting, before opening to others · `models/post.py` `Post.sha256`, `library/posts.refuse_known_file`, `routes/posts_media._media_post` · UNCLAIMED
- [ ] **One account can take every download and conversion slot; target: share them fairly between accounts and limit how many unfinished uploads each may have** · hosting, before many join · `uploads/job_state.network_slots`, `transcode_slots`, `create_job` · UNCLAIMED
