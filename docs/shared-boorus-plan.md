# Shared boorus: browse and add other people's NekoBoorus

Status: written 2026-12-22. Built so far: A to D, and the server's half of stages 0 and 1. The owner answered the
questions on 2026-12-22 (section 8); one is open, with the default this plan assumes.
Frozen until somebody needs them (owner, 2026-12-23): applying to another server's list (`SettingsBooruApply.vue`) and
telling others that a server moved (`SettingsServerMoved.vue`). Their code stays; `frozen` in `settingsIndex.js` hides them.
Taking applications (`SettingsBooruList.vue`) shows only where it is on or somebody applied, so that a list can be worked off.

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
| Refusing links into the home network, also after a redirect or a DNS change | `public_addresses.py`, `core/public_fetch.py` |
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
except redeeming an invite and applying to the list.

| Request | Answer |
|---|---|
| `GET /boorus/{name}` | name, description, icon, post count, whether it has adult posts, API version, contact link |
| `GET /boorus/{name}/posts?q=&hide=&page=&limit=&sort=&order=` | posts, total, pages |
| `GET /boorus/{name}/tags?q=` | tag suggestions with counts from published posts only |
| `GET /boorus/{name}/media/{thumbs or posts}/{file}` | the picture |
| `POST /boorus/{name}/invites/redeem` | a grant token, once |
| `GET /boorus` | the published boorus here that want to be found |
| `GET /directory` | the list this server's admin keeps (section 7) |
| `POST /directory/applications` | an application to be on that list, received |

Rules:

- **A post carries only**: id, SHA-256, MD5, size, dimensions, length, rating, tags
  with categories, date, and its source link if the owner allows that. Never the
  file name, notes, comments, pools, favourites, AI analysis, or who else can see it.
- **The visitor's search is added to the publishing rule as a separate
  condition**, never joined to it as text: `a OR b` must not open the rest of
  the library. `fav:` and `pool:` are not available to visitors.
- **Originals can be downloaded**, always; there is no switch for it.
- **Their EXIF data is removed first**, because it can hold where a photo was taken.
  This is on by default and the owner can turn it off when the data is wanted. The way
  up (orientation) is kept, and the picture is not compressed again. A file changed
  this way no longer matches its SHA-256, so the answer says so, and import does not
  take the difference for damage.
- **Limits per address and per grant**, answered with 429 and `Retry-After`.
  Pages and `limit` are capped.
- An unknown, unpublished or blocked booru all answer the same 404.
- Fields may be added to version 1, never removed or given another meaning.
- Published pictures may be kept by a CDN as they are, for a short time;
  private grants never are.

### 4.3 Tables

- `published_boorus`: owner (one each), name (unique here), title, description,
  ratings, required tags, excluded tags, everything (yes/no), keep EXIF (yes/no),
  show sources (yes/no), listed (yes/no), enabled.
- `booru_grants`: booru, label, invite code hash, expires, redeemed at, token
  hash, last used, revoked. Like API tokens, only hashes are stored.
- `directory_entries`: address, public key, booru name, title, note from the applicant, state
  (asked, listed, refused, removed), who decided and when.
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

**Invites.** One server switch, off by default and only for the admin, allows them.
While it is on, an account may invite people on other servers to look at its whole
library; for the server library only an admin may. There is nothing to choose per
invite: who should see only the published part gets the booru's address. Turning the
switch off stops the invites already given too, until it is on again.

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
- **EXIF data is removed** from what is added to it, as in 4.2, since a phone photo would
  otherwise show every account where it was taken. On by default; the admin can turn
  it off. Files in private libraries are never touched.
- **Publishing it** is up to the admin. Nobody is asked post by post: the terms (4.6)
  cover it.
- **The phone** syncs the account's own library and what the account added to this one, not the rest.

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
- The phone shows what its account added there, so that a picture sent from it does not seem to
  vanish. An app up to 4.7.0 does not, and says nothing beforehand.

### 4.6 Terms

A text the admin can write and turn on at any time. It is shown where an account is made
(the sign-up page has its own row in the queues) and linked from the sign-in page: **having an account is agreeing to it**. Nothing is
locked, asked again or recorded.

A starting text is offered. It says that what goes into the server library is seen by
every account and may be published on the internet.

### 4.7 What an account may do

No roles and no permission system. There are admins and standard accounts, and a few
plain ticks per account on the Users page: may browse boorus, may add to the server
library, and the storage limit. Each is a row in the queues already; they share one
place on that page and one function each in `accounts`. An invite tick can join them if
the server switch turns out too coarse.

### 4.8 Each server's key

A server makes a key pair (Ed25519) the first time it needs one. The private half stays on
the server, beside the settings, and is part of the backup. The public half is in the
answer at `/api/public/v1/server`.

- **It signs** applications to a list, and later whatever else one server tells another.
  What is signed names the receiving server and the time, so it cannot be used elsewhere
  or again.
- **A key alone does not prove an address**: anyone can make a key and claim to be
  `example.org`. So the first time, the public key is fetched from the address itself
  over HTTPS and must match the signature. From then on it is remembered.
- **A known key is recognised** when a booru moves: a message signed with the old key names
  the new address, and lists and saved boorus follow.
- **Another key at a known address** is not trusted by itself. The admin sees it and
  decides: the server may have been set up again, or the address may have a new owner.
- Python has no Ed25519 of its own, so this adds `cryptography` to the base install and to
  the packaged app: a new dependency, checked when the stage is built.

## 5. Web app

- **Settings, "My public booru"**: on/off, name, what is let out, with a preview
  of exactly what a visitor sees and the number of posts, before it goes live.
  Below it the invites, while the server allows them: make, copy, see last use, revoke.
- **Public page `/b/<name>`**: grid, search, post view, no sign-in. It has an
  "Add to my NekoBooru" button. Search engines are asked to stay out unless the
  owner allows them.
- **Browse page** (new screen package `explore`): "My boorus" (order, remove),
  "Add by link" with a preview of name, icon and a few posts, and "Find more".
- **Home search**: a saved booru is a source with its icon in the picker and in the
  tag menu ("Search on ..."). The rating boxes work for it as for every booru; adult
  posts get no extra step.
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
| 5 | Find boorus to add | "Find more": your server's own list, which others apply to, and boorus shown by those you added | Medium |
| 6 | Follow a search on a booru and see what is new | A quiet check about once an hour, a "New" page, no pushing | Medium |

Later, not planned: saved boorus in the Android app; adding other booru software
(Danbooru, Gelbooru or Moebooru style sites) by link. The `kind` column leaves
room for the second.

**Finding boorus (stage 5)** has no central server and no central list:
1. *Each server's own list.* Anyone who runs a NekoBooru can **apply** to be on another
   server's list. That server's admin looks at each application by hand and lists or
   refuses it. The list is public, and it fills the browse page of that server's accounts.
   - An application is **signed with the applying server's key** (4.8), so nobody can be
     put forward by someone else.
   - One open application per booru, a limit per address, and an admin can stop taking
     them. Listed boorus that stay unreachable are marked, not removed.
   - Adult boorus are listed like any other.
2. *Neighbours.* A booru's owner may show which boorus they added. Off by default.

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
beyond the list in 4.2 is sent; a published photo carries no GPS position; turning it
off closes every address at once.
Stage 2: an address into the home network is refused, also through a redirect; one
account's saved boorus and tokens cannot be seen or used by another; SVG and
HTML are not passed on; opening an add link adds nothing.
Stage 4: an invite works once, not after it expires; a revoked grant fails on the
next request, and so does every grant while the switch is off; a standard account cannot
invite to the server library.
Stage 5: an application whose signature does not match the key at its address is dropped,
and so is one sent a second time or meant for another server; only an admin sees and decides
applications.

## 8. The owner's answers

All of 2026-12-22, except the open one.

| # | Question | Answer |
|---|---|---|
| 1 | One account's library, or one for everybody too? | Always one library; one of them can be the server library |
| 2 | What does an invite open? | The whole library. No choices per invite: one server switch, which only an admin can turn on. No permission system for now (4.7) |
| 3 | May visitors download originals? | Yes, always |
| 4 | Remove EXIF data? | Yes by default, with a switch for when it is wanted |
| 5 | Who looks after the list of boorus? | Each server's admin, by hand; people apply to be listed, and applications are signed with the server's key (4.8) |
| 6 | Are boorus with adult posts allowed? | Yes, without extra restrictions |
| 7 | Who gets reports about a booru? | **Open.** Default: its owner, through a contact link; for the server library its admins. Anyone can hide a booru for themselves, and an admin can take one off the list |
| 8 | May the server library be published with other people's uploads in it? | Yes. The terms say so, and having an account is agreeing to them; no locks (4.6) |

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
