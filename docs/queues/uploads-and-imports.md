# Uploads and imports - open queue

Uploads, URL and yt-dlp downloads, one-click site imports, the browser
extension's import flows, and importing from booru search. Rows: one line and a
pointer (`- [ ] **what** · area · evidence · status`); claim with
`**TAKEN <date> <who>**` before starting; the landing commit deletes the row.
Where a row and its evidence disagree, the evidence wins.

## Open
- [ ] **yt-dlp's own FFmpeg steps (merge, fixup) open downloaded files by content, so a playlist saved as a video might name local files; check, and force the format as `media_input` does** · uploads · `public_youtube_dl` in `backend/app/services/public_fetch.py` (from reading, not reproduced) · **TAKEN 2026-12-22 main**
- [ ] **Photos with an EXIF rotation get a sideways thumbnail and swapped width and height; use `ImageOps.exif_transpose`** · media · `create_image_thumbnail` in `backend/app/media/thumbnails.py`, `get_image_dimensions` in `backend/app/media/probe.py` (from reading) · **TAKEN 2026-12-22 L3**
- [ ] **Rotated videos saved before c95040a keep swapped width and height; re-probe stored videos once** · media · `get_media_info` in `backend/app/media/probe.py` · **TAKEN 2026-12-22 L3**
- [ ] **Uploads that never become a post stay in `uploads/` for ever, with their `.owner` file; sweep old ones** · uploads · `backend/app/media/pending_uploads.py` · **TAKEN 2026-12-22 main**
