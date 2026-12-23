# Uploads and imports - open queue

Uploads, URL and yt-dlp downloads, one-click site imports, the browser
extension's import flows, and importing from booru search. Rows: one line and a
pointer (`- [ ] **what** · area · evidence · status`); claim with
`**TAKEN <date> <who>**` before starting; the landing commit deletes the row.
Where a row and its evidence disagree, the evidence wins.

## Open

- [ ] **The Android app sends a file and has it saved in one request each, which a CDN cuts off; target: pieces, then POST /api/posts with `mayAnswerLater`, then ask the job. Needs a phone release** · android · `SyncRepository.kt` `uploadFile`, `pushOne` · UNCLAIMED
- [ ] **`/uploads/from-url`, `/from-ytdlp` and `/from-booru` download within one request, so a slow or large download still ends at a CDN's 100 s; target: the extension and web imports use a download job** · uploads · `uploads/routes/imports.py` · UNCLAIMED
- [ ] **A job's file counts for nobody once an admin deleted the post made of it, until the job is cleared; target: count it as a waiting upload** · accounts · uploads/waiting._files_that_are_posts, accounts/storage._takes_room · UNCLAIMED
