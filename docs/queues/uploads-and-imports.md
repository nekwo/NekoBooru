# Uploads and imports - open queue

Uploads, URL and yt-dlp downloads, one-click site imports, the browser
extension's import flows, and importing from booru search. Rows: one line and a
pointer (`- [ ] **what** · area · evidence · status`); claim with
`**TAKEN <date> <who>**` before starting; the landing commit deletes the row.
Where a row and its evidence disagree, the evidence wins.

## Open

- [ ] **Outside the container yt-dlp has no JavaScript runtime and not its `yt-dlp-ejs` part, which it wants for YouTube, and the update in Settings would leave that part at an old version; target: the update takes `yt-dlp[default]`, and a missing runtime is said in Settings with what to install** · uploads · `backend/requirements.txt`, `system/ytdlp_updates.py` · **TAKEN 2026-12-22 W6-video**
- [ ] **A server killed while saving a post leaves the half-made thumbnail `thumbs/xx/<uuid>.jpg` for good; target: it is made in the uploads folder, which is cleared after a week** · library · `library/stored_files.make_thumbnail`, `StoredFile.place_to_make` · **TAKEN 2026-12-22 W6-uploads**
- [ ] **Extension, web booru imports and sync push save in one request (14.5 s for 3 GB, plus object storage); target: large files go through a job there too** · hosting behind a CDN · `sync/push.py`, `boorus/importing/useImportQueue.js`, `site-import.js` importOne · **TAKEN 2026-12-22 W6-uploads**
- [ ] **A direct link on the upload page may bring 100 MB while `/uploads/from-url` takes 4 GB; target: one limit** · uploads · `uploads/file_jobs.run_direct` · **TAKEN 2026-12-22 W6-uploads**
- [ ] **Several POST /api/posts at once with one upload token answer 500; the later ones should hear that it is used** · library · create_post_from_upload in library/routes/posts.py · **TAKEN 2026-12-22 W6-uploads**
- [ ] **yt-dlp runs inside the server process, so a page of the allowed 8 MB still stalls everybody for up to 1 s and its memory has no limit; run it in a child process with memory and time limits. The packaged app has no Python to start: it needs an entry of its own in the exe (`multiprocessing.freeze_support` or a `--ytdlp` argument), progress, cancelling and cookies over a pipe, and the address check and proxy set up in the child** · uploads · `uploads/ytdlp.py` `_ytdlp_class`, `ytdlp_answers.py` · **TAKEN 2026-12-22 W6-video**
- [ ] **The pixel limit looks at the first picture track, FFmpeg decodes the default one: an MP4 of 64x64 and 640x480 with the second as default gave a 640x480 thumbnail. Check every track, or name the one that is decoded** · media · `media/probe.py` `get_video_info`, `upload_check.check_video`, `thumbnails.create_video_thumbnail` · **TAKEN 2026-12-22 W6-video**
- [ ] **Uploads never made into a post take room for up to 7 days, and nothing shows or removes them: show them beside the storage used, with a way to delete them** · uploads, settings · `uploads/waiting.py`, `accounts/routes/account.py` · **TAKEN 2026-12-22 W6-uploads**
- [ ] **Videos added to the server library before `c4b8d9c` with "Remove hidden details" on keep their subtitles and SEI text; clean them once, which changes their hash** · media, library · `media/metadata.py` `_write_video` · **TAKEN 2026-12-22 W6-uploads**
