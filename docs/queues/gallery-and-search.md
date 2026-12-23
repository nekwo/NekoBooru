# Gallery and search - open queue

The home gallery, library search, the post page's display, and browsing other
boorus. Rows: one line and a pointer (`- [ ] **what** · area · evidence · status`);
claim with `**TAKEN <date> <who>**` before starting; the landing commit deletes
the row. Where a row and its evidence disagree, the evidence wins.

## Open
- [ ] **Tag suggestions stay silent when Danbooru or Gelbooru refuses or is slow, so "no such tag" and "not answered" look the same; target: the answer of `/api/tags/autocomplete` can say which booru did not answer, and the lists show it** · boorus, tags · `backend/app/boorus/suggest.py` `suggest_tags`, `backend/app/tags/router.py` `autocomplete_tags` · **TAKEN 2026-12-23 orchestrator**
- [ ] **Owner decides: with 10 library tags that fit, the boorus are never asked, so a large library hides new tags until more letters are typed; keep a few lines of the list for booru tags?** · tags · `backend/app/tags/search.py` `add_booru_suggestions`, `frontend/src/tags/tagLookup.js` `LIST_LENGTH` · **TAKEN 2026-12-23 orchestrator**
