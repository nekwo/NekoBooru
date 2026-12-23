# Uploads and imports - open queue

Uploads, URL and yt-dlp downloads, one-click site imports, the browser
extension's import flows, and importing from booru search. Rows: one line and a
pointer (`- [ ] **what** · area · evidence · status`); claim with
`**TAKEN <date> <who>**` before starting; the landing commit deletes the row.
Where a row and its evidence disagree, the evidence wins.

## Open
- [ ] **Uploads fail over plain http from another device: `crypto.randomUUID` is only there on https and localhost; target: the import queue's fallback as one shared helper** · upload page · `upload/useUploadQueue.js`, `useUploadSources.js`, `RemoteClipEditor.vue`, `boorus/importing/useImportQueue.js` · **TAKEN 2026-12-23 S3-clients**
- [ ] **The extension's options page sends the saved token to whatever address is typed; target: only to the saved server, and the token goes when the address changes** · extension · `options/options.js` `loadInstanceOptions`, `shared/neko-auth.js` · **TAKEN 2026-12-23 S3-clients**
- [ ] **Removing hidden details from a file loses its original MD5 for good, which booru lookups match on, and the search finds neither original hash; target: keep `original_md5` and ask both in search and lookup** · server library · `library/stored_files.py` `remove_metadata`, `library/query.py`, `boorus/in_library.py` (9208e2d) · **TAKEN 2026-12-23 S4-library**
- [ ] **A third slow download of one account is refused after 30 s though the server is idle, also with `mayAnswerLater`; target: it waits its turn, and idle slots may be used** · imports · `uploads/routes/imports.py`, `uploads/job_state.py` · **TAKEN 2026-12-23 S4-library**
- [ ] **A small upload is deleted when saving it fails for a passing reason, though the answer says to try again; target: delete it on success or a final refusal only** · uploads · `library/posts.py` `create_post` · **TAKEN 2026-12-23 S4-library**
- [ ] **A file an admin deleted can be added again once the deletion is cleaned up after 30 days; target: the mark that stays counts too** · server library · `library/posts.py`, `library/deleted_posts.py` · **TAKEN 2026-12-23 S4-library**
- [ ] **"All uploads complete" shows when uploads failed; target: say how many failed** · upload page · `upload/useUploadQueue.js` · **TAKEN 2026-12-23 S3-clients**
- [ ] **Pushing a large pool from the phone takes about 0.8 ms a post (100,000: 92 s), seemingly one lookup each; target: look the posts up in batches** · sync · `sync/push.py` `_resolve_post_id` · **TAKEN 2026-12-23 S5-phone**
- [ ] **The phone seems to upload a file again after each passing failure (read, not run), and each copy counts towards the storage limit for up to a week; target: keep the upload token and send it again** · android · `data/NewPosts.kt`, `library/posts.py` `create_post` · **TAKEN 2026-12-23 S5-phone**
- [ ] **The extension's own text for `deleted_by_admin` says only "restore"; after the clean-up an admin has to add the file; target: the server's wording** · extension · `browser-extension/shared/server-library.js` · **TAKEN 2026-12-23 S3-clients**
