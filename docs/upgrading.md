# Upgrading from 4.7.0 to 4.9.0

Your library, accounts and settings are kept. The first start brings the database up to date and
saves a copy of it as it was in `data/backups` before that. On a large library this takes a while:
let it finish.

Upgrade the server first, then the browser extension and the phone app. The old extension and phone
app should go on working with the new server. **Going back** to 4.7.0 means putting that copy of the
database back; what was added since is not in it.

## What you may have to do

| If you | then |
|---|---|
| installed the AI packages | run `install-ai` again (or Settings > AI tagging > Update AI software). The old ones go on working until you do. On Windows with an NVIDIA card this needs Python 3.11 or newer. |
| have the server fetch links from your home network | set `NEKO_ALLOW_PRIVATE_FETCH=true`. Such addresses are refused now, because any account could have read your router with them. |
| let other accounts download videos with your saved cookies | tick "Use them for every account's downloads" in Settings > Uploads. By default they are used for admins only. |
| open the API's pages at `/docs` | set `NEKO_API_DOCS=true`. |
| show NekoBooru inside another page, such as a home dashboard | open it in a tab. Browsers are told not to show it in a frame, and no setting changes that. |
| read `/api/stats` or `/api/settings/stats` in a script | read `/api/settings/dashboard`, which has the same numbers. |
| run it behind a reverse proxy | name the proxy in `NEKO_TRUSTED_PROXIES`, or all visitors look like one ([hosting.md](hosting.md)). |
| point the extension at another server | log in there again. The token of the old server is no longer sent to a new address. |

**The phone app** cannot be installed over one that was signed with another key. If Android refuses the
new one, sync the old app first, then remove it and install the new one.

## What behaves differently

- **AI ratings.** With several models the middle verdict counts instead of the strictest, but a single
  "unsafe" still makes the post at least sketchy. A doubtful verdict never lowers a post you rated unsafe.
- **AI tags.** Tagging many posts only adds tags. What you change while it runs stays, and so do tags like
  `highres` that models may not add. A copy of the database is made before every such job.
- **Uploads that never became a post** are deleted after a week.
- **Search.** `-cat OR dog` finds what has no cat or has a dog.
- **Sharing.** A library that somebody shares with you shows up once you accept it. What was shared
  before stays.
- **Large requests** are refused, except uploads: 2 MB, or 8 MB for the few that carry long lists.
- **Wrong passwords** slow the next attempts down.
- **Hosting for others** (sign-up, terms, reports, public booru, server library) is behind the switch
  "Other people use this server" in Settings > Server. It is on by itself where something of it is in use.

Not tried on a real provider yet: object storage and the image CDN. Both are off unless you set them up.
