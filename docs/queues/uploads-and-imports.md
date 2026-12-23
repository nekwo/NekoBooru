# Uploads and imports - open queue

Uploads, URL and yt-dlp downloads, one-click site imports, the browser
extension's import flows, and importing from booru search. Rows: one line and a
pointer (`- [ ] **what** · area · evidence · status`); claim with
`**TAKEN <date> <who>**` before starting; the landing commit deletes the row.
Where a row and its evidence disagree, the evidence wins.

## Open

- [ ] **Importing a Pixiv post that is already there still waits for its AI tags in one long request; target: it is put in the queue of tagging after saving** · extension, ai · `site-import/site-import.js` mergeDuplicate, `POST /api/posts/{id}/auto-tags/apply` · **TAKEN 2026-12-22 W5-uploads**
- [ ] **Saving a very large file is still one request that hashes it twice, makes the thumbnail and sends it to object storage; target: large files are saved by a job that answers at once** · hosting behind a CDN · `library/posts.create_post`, `NEKO_MAX_UPLOAD_SIZE` (100 MB for jobs) · **TAKEN 2026-12-22 W5-uploads**
- [ ] **An upload job takes 100 MB while pieces and direct uploads take 4 GB: give local jobs the direct limit, then drop the web page's way around it** · uploads · backend/app/uploads/file_jobs.py create_ingest_job, frontend/src/upload/useUploadQueue.js jobFor · **TAKEN 2026-12-22 W5-uploads**
- [ ] **Retry on a failed link import asks the server again, but the upload page no longer follows the job** · upload · frontend/src/upload/useUploadQueue.js retryQueueJob · **TAKEN 2026-12-22 W5-uploads**
- [ ] **A server killed between committing a change and removing the file it freed (taking a post down, replacing its file, moving it to the server library), or between placing a file in the local folder and saving its post, leaves that file for good; target: removing.erase_post, posts.replace_post_file and moving._move write it down in their own transaction** · library · library/files_to_remove.write_down · **TAKEN 2026-12-22 W5-uploads**
- [ ] **Outside the container yt-dlp has no JavaScript runtime and not its `yt-dlp-ejs` part, which it wants for YouTube, and the update in Settings would leave that part at an old version; target: the update takes `yt-dlp[default]`, and a missing runtime is said in Settings with what to install** · uploads · `backend/requirements.txt`, `system/ytdlp_updates.py` · UNCLAIMED
