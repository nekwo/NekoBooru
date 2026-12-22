# Shared boorus: browse and add other people's NekoBoorus

Status: draft, written 2026-12-22. Nothing is built. The questions in section 8
are the owner's; each open one has a default this plan assumes until answered.

## 1. Goal

- An account can publish part of its library as a **public booru**.
- Another person adds that booru once, on their own NekoBooru. It is saved on
  their account, so it shows up as a source in the home search and in the
  extension's menus without setting it up twice.
- Friends can share privately between two servers with an **invite link**.
- A page in the app helps people **find** boorus to add.
- One library can be the **server library**: everyone on that server sees it, and
  chosen people add to it.

Not a goal: servers pushing posts to each other (as Mastodon does). A booru is
only ever *read* by others. Copies that spread by themselves cannot be deleted,
moderated or kept free of spam. Importing a post stays something a person does.

## 2. Decisions

1. **A booru is always one library's published part** (owner, 2026-12-22). A server
   gets a booru of its own by publishing its server library (section 4.5), which is
   one library like any other. The address is `https://<host>/b/<name>`.
2. **Off by default, twice.** The admin allows publishing on the server; then
   each account chooses to publish. Existing libraries stay private.
3. **Publishing names what is let out, never what is held back.** The owner picks
   the ratings and at least one tag a post must carry (for example `public`);
   excluded tags narrow it further. "Everything" is a separate, explicit choice.
4. **Your own server does the asking.** The browser and the extension talk to
   their home server, which asks the other one. Other servers never see a
   visitor's address, and there is one place for limits, caching and blocking.
5. **The list lives on the account**, on the home server. Which sources are
   *ticked* stays per browser, as today.
6. **Add by link first**, invites second, the browse page third. The browse page
   needs published boorus to be worth opening.
7. **One new kind of source.** Every NekoBooru answers the same API, so a single
   adapter serves them all, and tags already share one spelling.

## 3. What exists and what is in the way

| Have | Where |
|---|---|
| Several sources in one search, paging, mixed feed, import queue | `frontend/src/boorus/`, `gallery/booru/` |
| One switch for who may browse boorus | `accounts/booru_access.booru_search_allowed` |
| Streaming someone else's pictures through our server | `boorus/gelbooru_media.py` |
| Refusing links into the home network, also after a redirect or a DNS change | `uploads/public_addresses.py`, `uploads/public_fetch.py` |
| Read-only sharing between accounts of one server | `accounts/sharing.py`, `LibraryShare` |

| In the way | What changes |
|---|---|
| Sources are a fixed list: `SITES` / `SOURCE_IDS` in `boorus/sites/types.js` (used by `splitKey`, the ticked sources, the ratings, the picker, the tag menu) and `SOURCES` in `boorus/in_library.py` | The five stay built in; saved boorus are added when the account is known. An unknown source in a kept address is dropped, as now |
| The home-network check sits in `uploads`, above `boorus`, which may not import it | Move both modules down to `core` first, in a commit of their own |
| "Already in library" goes by an id tag such as `danbooru_123`, or by MD5 | For a NekoBooru compare the file's SHA-256. No id tag: it would name the other server on every imported post |
| Every media address needs a sign-in | Published posts get addresses of their own (section 4.2) |
| A file can be in only one library per server | Row in `queues/uploads-and-imports.md`. Without it an import can be refused because another account here has the picture |

## 4. Server

### 4.1 Packages

- `boorus` (existing) gets the *reading* side: saved boorus, asking another
  server, relaying its pictures.
- `publishing` (new, above `library`, below `web`) gets the *offering* side: what
  an account publishes, invites, and the public API. It decides in one function
  which posts a visitor may see; nothing else does.

### 4.2 Public API, version 1

Under `/api/public/v1`. No session cookie is read here, and nothing here writes
except redeeming an invite.

| Request | Answer |
|---|---|
| `GET /boorus/{name}` | name, description, icon, post count, whether it has adult posts, API version, contact link |
| `GET /boorus/{name}/posts?q=&page=&limit=&sort=&order=` | posts, total, pages |
| `GET /boorus/{name}/tags?q=` | tag suggestions with counts from published posts only |
| `GET /boorus/{name}/media/{thumbs or posts}/{file}` | the picture |
| `POST /boorus/{name}/invites/redeem` | a grant token, once |
| `GET /boorus` | the boorus here that asked to be listed |

Rules:

- **A post carries only**: id, SHA-256, MD5, size, dimensions, length, rating, tags
  with categories, date, and its source link if the owner allows that. Never the
  file name, notes, comments, pools, favourites, AI analysis, or who else can see it.
- **The visitor's search is added to the publishing rule as a separate
  condition**, never joined to it as text: `a OR b` must not open the rest of
  the library. `fav:` and `pool:` are not available to visitors.
- **Originals can hold a camera's GPS position.** Published originals are served
  without their EXIF data, or only the thumbnail and a smaller copy are offered;
  the owner chooses (question 4). When the data is removed the file no longer
  matches its SHA-256, so the answer says so and import checks the post's hash
  against its own list only.
- **Limits per address and per grant**, answered with 429 and `Retry-After`.
  Pages and `limit` are capped.
- An unknown, unpublished or blocked booru all answer the same 404.
- Fields may be added to version 1, never removed or given another meaning.
- Published pictures may be kept by a CDN as they are, for a short time;
  private grants never are.

### 4.3 Tables

- `published_boorus`: owner (one each), name (unique here), title, description,
  ratings, required tags, excluded tags, everything (yes/no), originals (yes/no),
  show sources (yes/no), listed (yes/no), enabled.
- `booru_grants`: booru, label, invite code hash, expires, redeemed at, token
  hash, whether it covers the published part or the whole library, last used,
  revoked. Like API tokens, only hashes are stored.
- `saved_boorus`: account, kind (`nekobooru`), server address, booru name, title,
  icon, grant token, order, added at. Unique per account and address.
  The token is needed in clear to use it: it stays on the server, never appears
  in an answer or a log, and is left out of anything exported.
- `hidden_boorus`: account (or the whole server when the admin sets it), address.

### 4.4 Our own API for saved boorus

`GET/POST/DELETE /api/boorus`, `POST /api/boorus/preview`,
`GET /api/boorus/{id}/posts`, `/tags`, `/media/...`. All need a sign-in and
`require_booru_search`.

- The browser names a **saved booru and a file**, never an address, so this is no
  open proxy. Only `preview` and adding take an address.
- HTTPS only, public addresses only, no redirect to another host.
- Answers from other servers are not trusted: at most 5 MB and 10 s for a page of
  posts; pictures only as JPEG, PNG, WebP, GIF, MP4 or WebM (no SVG, no HTML),
  sent on with `nosniff`; names and descriptions cut to a length and shown as
  plain text; ratings that are missing or unknown count as `unsafe`.
- A server that fails or says "slow down" is left alone for a while, by the rule
  in `boorus/outbound.py`.

### 4.5 The server library

Today every account's library is private, and an owner shares it by naming accounts
one by one, to look at only (`accounts/sharing.py`). The server library is the same
thing with two additions: everyone has it, and some may add to it.

- **Choosing it.** The admin picks one account, or none, which is the default. A
  separate account is suggested, because everything in that library becomes
  visible to every account, new ones included. The page says so, with the number of
  posts, before it is saved.
- **Seeing it** goes through the one rule that decides whose libraries an account may
  see: `_owners_sharing_with()` also answers the server library. No route changes.
- **Adding to it.** The admin allows accounts one by one. They choose "My library" or
  "Server library" when uploading and importing. Their own library stays the default.
- **Changing it.** A post remembers who added it (`posts.added_by_id`). That person may
  edit and delete it, as long as they may still add; an admin may change any post in
  it. Everyone else is refused, as with any shared library. Today's rule for writing
  (`owner_id == user.id`) becomes one function in `accounts`, used by every write.
- **Tags, aliases and pools** belong to the server library, not to who added a post.
  Contributors create tags by using them; renaming, merging and aliases are the admin's.
- **Leaving.** Deleting an account keeps the posts it added there.
- **The phone** syncs only the account's own library, as today. A row can change that later.

The same file must be allowed in two libraries first (row in
`queues/uploads-and-imports.md`), or nobody could keep a copy of a server post.

**"Everyone shares their uploads"** (owner, 2026-12-22) is a server setting, off by
default, for the admin. While it is on, whatever a standard account adds goes into the
server library, so every account sees it.

- It needs a server library to be chosen, and says so when there is none.
- **It is enforced on the server**, in the one function that creates posts, so it holds
  for uploads, links, booru imports, the extension and the phone alike. A request
  for "My library" is refused, not quietly changed.
- Standard accounts may then all add to the server library, without being allowed one by
  one, and may edit and delete what they added themselves. Admins still choose.
- **What was uploaded before stays private.** Turning it on never opens an existing
  library. An owner may move posts over by hand.
- **People are told**: a notice when it is turned on, and "Everyone on this server will
  see this" in every upload and import screen, the extension's and the phone's included.
- Turning it off gives back the choice for new uploads. What was shared stays in the
  server library.
- The phone shows only its own library today, so a picture sent from it would seem to
  vanish. It must at least show what its account added there before this is offered.

## 5. Web app

- **Settings, "My public booru"**: on/off, name, what is let out, with a preview
  of exactly what a visitor sees and the number of posts, before it goes live.
  Below it the invites: make, copy, see last use, revoke.
- **Public page `/b/<name>`**: grid, search, post view, no sign-in. It has an
  "Add to my NekoBooru" button. Search engines are asked to stay out unless the
  owner allows them.
- **Browse page** (new screen package `explore`): "My boorus" (order, remove),
  "Add by link" with a preview of name, icon and a few posts, and "Find more".
- **Home search**: a saved booru is a source with its icon in the picker and in the
  tag menu ("Search on ..."). Adult posts of a booru are blurred until the user
  allows them for that booru.
- **Import**: through the existing queue. The original source link is kept; if there
  is none, the post's address on that booru becomes the source.

**Adding from a public page** works without the extension too: the page asks once
for the visitor's own NekoBooru address and opens
`https://<home>/explore?add=<booru address>` there. Opening that link only shows
the preview; adding always takes a click, so a link cannot add a booru by itself.

## 6. Extension

- Fetches the account's saved boorus from its server and shows them where it
  shows boorus today. Nothing is stored twice; adding or removing in either place
  is the same list.
- On another NekoBooru's public page: "Add this booru" and "Import" on posts.
  The page is recognised by a `<meta name="nekobooru-booru">` tag, and the
  button only opens our own server's preview.

## 7. Stages

Each stage is useful by itself and lands complete with its tests. The hosting rows
marked "before opening to others" in the queues come before stage 1 is used on
the open internet. A to D concern one server only: they need none of the other
stages, and the others need none of them.

| Stage | What a person can do | Main work | Size |
|---|---|---|---|
| A | See whose post it is, filter by library, no buttons that cannot work | The sharing rows in the queues | Small |
| B | Everyone on a server sees one common library | The server library, to look at (section 4.5) | Small |
| C | Chosen people add to it | `added_by_id`, one rule for writing, choosing the library when uploading | Medium |
| D | The admin makes every standard account share what it uploads | The setting, the check where posts are created, the notices, the phone showing its own additions | Medium |
| 0 | Nothing new | Move the home-network check to `core`; make the source list changeable at runtime | Small |
| 1 | Publish part of a library; anyone can look at it in a browser | `publishing`, public API, public page, settings card | Large |
| 2 | Add a booru by link; search, view and import from it in the web app | `saved_boorus`, relay, NekoBooru adapter, "My boorus" | Large |
| 3 | See and add the same boorus in the extension | Saved list in the menus, "Add this booru" | Medium |
| 4 | Give a friend private access and take it back | `booru_grants`, invite links | Medium |
| 5 | Find boorus to add | "Find more": boorus shown by those you added, and a reviewed public list | Medium |
| 6 | Follow a search on a booru and see what is new | A quiet check about once an hour, a "New" page, no pushing | Medium |

Later, not planned: saved boorus in the Android app; adding other booru software
(Danbooru, Gelbooru or Moebooru style sites) by link. The `kind` column leaves
room for the second.

**Finding boorus (stage 5)** has no central server that must stay up:
1. *Neighbours*: a booru's owner may show which boorus they added. Off by default.
2. *A public list*: one file in a public repository. Owners ask to be added and
   someone reviews it. Each NekoBooru reads it once a day, and an admin can point
   to another list or to none.

### Tests that must exist

Stages B and C: an account sees the server library without being named, and stops
seeing it when it is switched off; someone who may not add is refused by upload,
import, edit and delete; a contributor cannot change another's post, nor their own
once they may no longer add; choosing the server library shows nobody any other
library.
Stage D: with the setting on, every way of adding a post puts a standard account's in
the server library, and asking for the private one is refused; posts from before stay
invisible to others; only an admin can change the setting.
Stage 1: an unpublished post cannot be reached by search, suggestion, id, file
address or count; `OR`, `fav:` and `pool:` do not widen the result; no field
beyond the list in 4.2 is sent; turning it off closes every address at once.
Stage 2: an address into the home network is refused, also through a redirect; one
account's saved boorus and tokens cannot be seen or used by another; SVG and
HTML are not passed on; opening an add link adds nothing.
Stage 4: an invite works once, not after it expires; a revoked grant fails on the
next request; a grant for the published part does not reach the rest.

## 8. Questions for the owner

| # | Question | Default |
|---|---|---|
| 1 | Is a booru one account's library, or may a server also have one for everybody? | **Answered 2026-12-22:** always one library; one of them can be the server library |
| 2 | May an invite open the whole library, or only the published part? | The owner picks for each invite |
| 3 | May visitors download originals? | Yes, if the owner ticks it |
| 4 | Published originals: remove EXIF data, or offer only smaller copies? | Remove it |
| 5 | Who looks after the public list, and by which rules? | You, by hand, no list until stage 5 |
| 6 | Are boorus with adult posts allowed on the public list? | Yes, marked, and hidden until a user asks for them |
| 7 | Who gets reports about a booru? | Its owner through a contact link, plus hiding it for yourself; the list's keeper can drop it from the list |

## 9. Risks

- **Letting out too much.** The worst mistake here, and it cannot be undone once
  someone has copied it. Hence the allow-list, the preview, and the tests above.
- **Law.** Showing other people's pictures in public carries duties that private
  use does not, and rules on adult content and age checks differ by country. The
  settings page says so before the first publish; each owner answers for their
  own booru.
- **Copies remain.** Removing a post stops new visitors at once. What others
  imported stays with them, and the app says so.
- **Load.** One popular booru can fill a home connection. Limits come with stage 1;
  the optional image CDN in the queue helps after that.
- **Few reachable servers.** Most installs answer only on their own computer.
  They can add boorus but not publish one until they are hosted.
