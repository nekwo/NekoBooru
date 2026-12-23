# Uploads and imports - open queue

Uploads, URL and yt-dlp downloads, one-click site imports, the browser
extension's import flows, and importing from booru search. Rows: one line and a
pointer (`- [ ] **what** · area · evidence · status`); claim with
`**TAKEN <date> <who>**` before starting; the landing commit deletes the row.
Where a row and its evidence disagree, the evidence wins.

## Open

- [ ] **The Android app sends a file and has it saved in one request each, which a CDN cuts off; target: pieces, then POST /api/posts with `mayAnswerLater`, then ask the job. Needs a phone release** · android · `SyncRepository.kt` `uploadFile`, `pushOne` · **TAKEN 2026-12-23 L1-phone**
- [ ] **The phone sends a file again at every sync, for good and without a word, when the server refuses it for good: one that was deleted from the server library or blocked; target: it stops trying at the codes `deleted_by_admin` and `file_blocked` and says why. Needs a phone release** · android · `SyncRepository.push` · **TAKEN 2026-12-23 L1-phone**
- [ ] **The Android app has the server fetch a link within one request, which a CDN cuts off after 100 s; target: send `mayAnswerLater` and ask `/api/uploads/imports/{id}` until it is done. Needs a phone release** · android · `NekoBooruApi.kt` (`from-url`, `from-ytdlp`), `uploads/later.py` · **TAKEN 2026-12-23 L1-phone**
