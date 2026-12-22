# Gallery and search - open queue

The home gallery, library search, the post page's display, and browsing other
boorus. Rows: one line and a pointer (`- [ ] **what** · area · evidence · status`);
claim with `**TAKEN <date> <who>**` before starting; the landing commit deletes
the row. Where a row and its evidence disagree, the evidence wins.

## Open

- [ ] **Listing, searching and stepping through posts re-sorts the whole library: 23k posts / 960k tag links take 0.2-0.6 s a page; target under 50 ms on the server for the home page and prev/next, and clearly faster tag searches** · library · `search_posts`, `get_post_neighbors`, `post_page_dicts`; an `(owner_id, created_at, id)` index takes page 1 from 106 ms to 0.2 ms · **TAKEN 2026-12-22 perf-1-library**
- [ ] **Serving is slow: 100 thumbnails take 3-6 s (several queries each, no Cache-Control), scripts and JSON go out uncompressed, and the first `/api/auto-tags/status` imports torch for 9-18 s; target 100 cached thumbnails without a request, uncached under 1 s, and an AI status that never blocks a page** · serving · `posts_media.serve_thumbnail`, `get_current_user`, `web/frontend.py`, `loading.status`, `torch_runtime_info` · **TAKEN 2026-12-22 perf-2-serving**
- [ ] **Screens wait in line for requests that could overlap: sign-in status, then the user, then the screen's code, then its data; a post opened from the grid starts blank; target the least possible time to first thumbnail and an instant post page from the grid and with the arrow keys** · web app · `main.js`, `account/auth.js`, `PostView.loadPost`, `loadAutoTagControls`, `PostGrid`, `PostCard` · **TAKEN 2026-12-22 perf-3-web**
