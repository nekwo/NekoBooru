# Web app package map

Every file under `frontend/src/` is in one of seventeen packages, one folder each,
grouped by what it is for rather than by file type. A package's `index.js` is its
door: other packages import only from there, and only from packages below their own.
`frontend/src/packageBoundaries.test.js` holds the order and fails on an import that
points upwards or goes past a door.

## Package map

Lowest first. A package may import the ones above it in this table, never the ones
below it.

| # | Package | Owns | Imports |
|---|---|---|---|
| 1 | `api` | every call to our own server | nothing |
| 2 | `ui` | pager, fold-out section, dialog frame, sizes and durations, unsaved-changes check, random ids, where a file may be read when pictures come from a CDN | nothing |
| 3 | `account` | who is signed in, signing in and up, the terms, the admin's pages (users, sign-up codes, reports, blocked files, what admins did) and notices | api, ui |
| 4 | `media` | the image and video viewer, making a smaller copy of a file | api, ui |
| 5 | `boorus` | searching boorus, their tag spelling, importing from them, which ones are ticked | api, account |
| 6 | `tags` | tag inputs and lists, the order of tag groups, the Tags screen | api, ui, account, boorus |
| 7 | `ai` | the AI model list the server describes | api |
| 8 | `posts` | the library's posts as a list: which posts are known, which you may change, where new ones go, the search's address, cards, grid; a published post and its grid | api, ui, account, tags |
| 9 | `pools` | the pool screens, the pool list others add to | api, ui, account, posts |
| 10 | `post` | one post: the library's and a booru's | api, ui, account, media, boorus, tags, ai, posts, pools |
| 11 | `upload` | the Upload screen, video clips | api, ui, account, tags, ai, posts |
| 12 | `gallery` | the home grid, its booru results and batch tools | api, ui, account, media, boorus, tags, ai, posts, pools |
| 13 | `explore` | the Boorus screen: other people's NekoBoorus you added, finding more, what is new on them | api, ui, account, boorus, posts |
| 14 | `stats` | the Statistics screen | api, ui, account |
| 15 | `settings` | the Settings screen, setting up a public booru included | api, ui, account, ai, posts |
| 16 | `visitor` | somebody's public booru, for anyone with its address, and what an invite link opens; asks only the public API | api, ui, boorus, tags, posts |
| 17 | `app` | header, addresses, what stays open while you look at a post | everything |
| - | `main.js` | starting it all | app, account, boorus |

`post`, `upload`, `gallery`, `explore`, `stats`, `settings` and `visitor` are whole screens. None of them
imports another; what two of them share sits in a package below.

```mermaid
flowchart TD
  app --> gallery & post & upload & explore & stats & settings & visitor
  gallery --> pools & media & boorus & tags & ai
  post --> pools & media & boorus & tags & ai
  upload --> posts & tags & ai
  settings --> posts & ai & ui
  explore --> posts & boorus
  stats --> account & ui
  visitor --> posts & boorus
  pools --> posts
  tags --> boorus & ui
  posts --> tags
  boorus --> account
  account --> ui
  account & ai --> api
```

The diagram leaves out arrows already implied by a longer path, and some to `api`
and `ui`. The table has the full list.

## Folders inside the big packages

Four packages are split once more, by the same rule: a folder has a door, imports
only the folders above it in this table, and never the package's loose files. The
loose files put the package together and use every folder through its door. No other
package may use an inner door.

| Package | Folder | Owns |
|---|---|---|
| `boorus` | `sites` | the boorus we know, what a post from any of them looks like, the shared import rules |
| | `spelling` | what a tag or search is called on each booru, opening that search there |
| | `adapters` | asking each booru for its posts, at a pace it accepts |
| | `search` | which sources are ticked, their results, what is already in the library |
| | `importing` | bringing booru posts into the library, one at a time |
| `post` | `ai-tags` | choosing models, running them, reviewing the result, the saved description |
| | `optimize` | the smaller copy of this post's file |
| `gallery` | `batch` | what you can do to the selected posts |
| | `booru` | booru results in the grid, importing the selected ones |
| `settings` | `parts` | sections, rows, save buttons, the index of settings and its search |
| | `ai` | models, profiles, descriptions, where tagging runs, tagging the whole library |

The other packages are small enough to stay flat.

## Doors

- A door lists what others use and nothing else. Files inside a package import each
  other directly, never through their own door.
- The screens have no door. Only `app/router.js` opens them, straight from the view
  file, so that each is downloaded when it is first shown.
- `"sideEffects"` in `frontend/package.json` lets the build skip what a door names but
  the importer does not use. Without it, a door would pull its whole package into the
  first download. A new file that does something merely by being imported must be
  listed there.
- A stylesheet has no door: `<style src>` has to name the file. It still has to be in a
  package or folder below.
- Tests may import any file and mock the file itself, not the door.

## Less obvious placements

- **`boorus` is below `tags`.** The tag menu links to booru searches. The booru
  results and the Import card, which use tag inputs and post cards, are in `gallery`.
- **The booru adapters are not in the first download.** The door hands out
  `loadAdapter(site)`, which fetches `boorus/adapters/registry.js` when a booru is first
  searched, imported from or opened. Importing an adapter any other way
  puts all of them back into the home grid's download.
- **`boorus` does not import the router.** `main.js` hands it over
  (`mirrorSourcesInto`), so the ticked sources can be kept in the address.
- **The boorus an account saved are sources like the built-in ones.** `useSavedBoorusStore`
  in `boorus/search` loads the list with the account and hands it to `setAddedSites()`;
  nothing else keeps it. A screen waits for it only when its address or a kept tick names one.
- **The library search's address is in `posts`.** The grid in `gallery` uses it, and so
  does `app/openingRoute.js`, which sends the first request while the grid still loads.
  Whose library is searched is part of it; `tags` is below `posts` and is handed it.
- **The admin's pages are in `account`**, under one address with their own tabs
  (`AdminView.vue`). Settings of the server that are not about accounts, the terms
  included, are in `settings`.
- **What a visitor sees is drawn in `posts`.** The public page and the preview in the settings
  show the same `PublishedGrid` and `PublishedPost`, so the preview cannot differ.
- **`publicBooruApi`, `publishingApi`, `savedBoorusApi` and `imageCdnApi` are not part of `api`.**
  One screen each uses them, and that way only it downloads them.
- **A page for anyone does not ask who is there** (`forAnyone` in `app/router.js`): `main.js` skips
  the sign-in check, and `publicBooruApi` leaves out the cookie.
- **`AdminNotices` is fetched only for an admin.** The door hands out a component that
  loads itself, so nobody else downloads it.
- **A booru's post page is in `post`.** It is the same page frame as a library post.
- **Making a smaller copy is in `media`.** The post page and the gallery's batch panel
  share the choices, the job, the preview and the confirm dialog; each adds only its
  own wording and totals.
- **Where a new post goes is in `posts`.** Uploading, importing and making clips all ask
  `uploadLibrary.js` and show `UploadLibraryChoice.vue`.
- `boorus/sites/importRules.js`, `boorus/adapters/htmlEntities.js`, `posts/uploadLibrary.js` and
  `api/refusals.js` load three files the browser extension owns, so both clients follow the
  same rules and use the same words.
