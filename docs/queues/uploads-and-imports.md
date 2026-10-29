# Uploads and imports - open queue

Uploads, URL and yt-dlp downloads, one-click site imports, the browser
extension's import flows, and importing from booru search. Rows: one line and a
pointer (`- [ ] **what** · area · evidence · status`); claim with
`**TAKEN <date> <who>**` before starting; the landing commit deletes the row.
Where a row and its evidence disagree, the evidence wins.

## Open

- [ ] **The extension's Danbooru imports still have the backend download the original, which Danbooru's Cloudflare now answers 403; download it in the extension (it has host permissions) and upload the bytes, as the web app's queue now does** · browser extension · `browser-extension/site-import.js` uploadPath `from-url`, `frontend/src/remote/browserDownload.js` · UNCLAIMED
