# Uploads and imports - open queue

Uploads, URL and yt-dlp downloads, one-click site imports, the browser
extension's import flows, and importing from booru search. Rows: one line and a
pointer (`- [ ] **what** · area · evidence · status`); claim with
`**TAKEN <date> <who>**` before starting; the landing commit deletes the row.
Where a row and its evidence disagree, the evidence wins.

## Open

- [ ] **Upload-job publish drops tag categories and display names: `PublishRequest` takes only tags, so a local file published as an upload job files AI or imported character tags as general and loses qualifier spellings like `tokai teio (peak joy) (umamusume)`; accept `tagCategories` / `tagDisplayNames` and pass them from `useUploadQueue` the way the `createPost` branch does** · uploads · `backend/app/routers/upload_jobs.py` `PublishRequest`, `frontend/src/composables/useUploadQueue.js` `uploadAll` · **TAKEN 2026-12-21 L1-todos**

- [ ] **A restart leaves a running clip FFmpeg behind: it keeps encoding and holds the job's files open, so on Windows a retry cannot delete `sample-source*`; stop the child processes of active upload jobs when the server shuts down** · upload jobs · `_run_ffmpeg` in `backend/app/services/upload_job_runners.py`, `exit_when_server_stops` in `backend/app/services/app_restart.py`; seen 2026-12-02 · **TAKEN 2026-12-21 L1-todos**
- [ ] **A rotated phone video larger than the social limits comes out stretched: the Social / X size is worked out from the stored width and height, but FFmpeg turns the picture upright before scaling; swap the sides when `get_video_info` reports a 90 or 270 degree `rotation`** · media optimizer · `_optimize_video_to_temp` in `backend/app/services/media.py` · **TAKEN 2026-12-21 L1-todos**
