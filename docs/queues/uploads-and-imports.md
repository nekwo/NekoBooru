# Uploads and imports - open queue

Uploads, URL and yt-dlp downloads, one-click site imports, the browser
extension's import flows, and importing from booru search. Rows: one line and a
pointer (`- [ ] **what** · area · evidence · status`); claim with
`**TAKEN <date> <who>**` before starting; the landing commit deletes the row.
Where a row and its evidence disagree, the evidence wins.

## Open

- [ ] **The clip editor publishes tags without their category and display name, so a tag picked from a booru suggestion is filed as general; send `tagCategories` / `tagDisplayNames` as `useUploadQueue` does** · uploads · `publishClip` in `frontend/src/components/RemoteClipEditor.vue` · **TAKEN 2026-12-21 queue wave**
- [ ] **Rotated phone videos are stored with width and height swapped; store the upright size** · media · `get_media_info` in `backend/app/media/probe.py` returns `get_video_info`'s stored size · **TAKEN 2026-12-21 queue wave**
- [ ] **The web app and the extension decode HTML entities differently (`&nbsp;` only in the web app) and the web file's comment names the wrong counterpart; share one decoder or one fixture** · imports · `frontend/src/remote/htmlEntities.js`, `browser-extension/html-entities.js` · **TAKEN 2026-12-21 queue wave**
- [ ] **Upload jobs keep their own MIME-to-extension table without `image/jfif`, so such a link is refused as a job but accepted by the URL upload; use `MIME_TO_EXT` and `normalize_upload_extension`** · uploads · `_media_extension` in `backend/app/services/upload_jobs.py` · **TAKEN 2026-12-21 queue wave**
- [ ] **Upload and AI preview tokens are not tied to an account, only unguessable; record the owner and check it, as upload jobs do** · uploads · `register_upload` in `backend/app/media/pending_uploads.py`, `preview_jobs` in `backend/app/routers/uploads.py` · **TAKEN 2026-12-21 queue wave**
- [ ] **`POST /api/uploads` and `/from-url` ignore `max_upload_size`, so one request can fill the disk; stop at the limit as upload jobs do** · uploads · `backend/app/routers/uploads.py`, `upload_from_url` in `backend/app/routers/uploads_fetch.py` · **TAKEN 2026-12-21 queue wave**
- [ ] **When FFmpeg itself downloads a stream for yt-dlp, only the first address is checked; its redirects and playlist entries could still name the local network** · uploads · `PublicYoutubeDL.dl` in `backend/app/services/public_fetch.py` · **TAKEN 2026-12-21 queue wave**
