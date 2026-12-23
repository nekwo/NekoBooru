# What is left

The master pointer list. It routes to one queue per surface and to the active
programs; it holds no rows, counts or statuses of its own. Rules for filing,
claiming and landing rows are in [CLAUDE.md](../CLAUDE.md) ("Work tracking").

## Queues (filed by the surface the work serves)

| Surface | Queue |
|---|---|
| Gallery, search, post page, booru search browsing | [queues/gallery-and-search.md](queues/gallery-and-search.md) |
| Tagging, AI auto-tagging, tag management | [queues/tagging-and-ai.md](queues/tagging-and-ai.md) |
| Uploads, URL/site imports, browser extension, booru imports | [queues/uploads-and-imports.md](queues/uploads-and-imports.md) |
| Settings, accounts, admin, sharing | [queues/settings-and-accounts.md](queues/settings-and-accounts.md) |
| The repository itself: tests, gates, build, packaging, docs, file size, shared plumbing, dead code | [queues/repo-hygiene.md](queues/repo-hygiene.md) |

## Active programs

| Program | Plan | State |
|---|---|---|
| Hosting for others, CDN mode and shared boorus: the order the rows are worked in | [hosting-program-plan.md](hosting-program-plan.md) | Landed |
| Shared boorus: a server library, publishing part of a library, adding others' boorus, invites, a browse page | [shared-boorus-plan.md](shared-boorus-plan.md) | Landed; applying to another server's list and moving a server are frozen; the owner's answers are in section 8 |

Follow-ups from finished programs live in the queues above.

## Shipped programs (plans kept for reference)

| Program | Plan |
|---|---|
| Aggregated booru search with hold-to-select importing (P0-P7, landed 2026-10-13) | [booru-search-plan.md](booru-search-plan.md) |
