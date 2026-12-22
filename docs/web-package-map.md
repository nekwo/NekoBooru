# Web app package map

Every file under `frontend/src/` is in one of fifteen packages, one folder each,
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
| 2 | `ui` | pager, fold-out section, sizes and durations, unsaved-changes check | nothing |
| 3 | `account` | who is signed in, sign-in and user screens | api |
| 4 | `media` | the image and video viewer, choices for smaller copies | nothing |
| 5 | `boorus` | searching boorus, their tag spelling, importing from them, which ones are ticked | api, account |
| 6 | `tags` | tag inputs and lists, the Tags screen | api, ui, boorus |
| 7 | `ai` | the AI model list the server describes | api |
| 8 | `posts` | the library's posts as a list: store, cards, grid | api |
| 9 | `pools` | the pool screens, the pool list others add to | api, posts |
| 10 | `post` | one post: the library's and a booru's | api, ui, account, media, boorus, tags, ai, posts |
| 11 | `upload` | the Upload screen, video clips | api, tags, ai |
| 12 | `gallery` | the home grid, its booru results and batch tools | api, ui, account, media, boorus, tags, ai, posts, pools |
| 13 | `stats` | the Statistics screen | api, account |
| 14 | `settings` | the Settings screen | api, ui, account, ai |
| 15 | `app` | header, addresses, what stays open while you look at a post | everything |
| - | `main.js` | starting it all | app, account, boorus |

`post`, `upload`, `gallery`, `stats` and `settings` are whole screens. None of them
imports another; what two of them share sits in a package below.

```mermaid
flowchart TD
  app --> gallery & post & upload & stats & settings
  gallery --> pools & media & boorus & tags & ai
  post --> media & posts & tags & ai
  upload --> tags & ai
  settings --> account & ai & ui
  stats --> account
  pools --> posts
  tags --> boorus & ui
  boorus --> account
  account & posts & ai --> api
```

The diagram leaves out arrows already implied by a longer path, and some to `api`
and `ui`. The table has the full list.

## Doors

- A door lists what others use and nothing else. Files inside a package import each
  other directly, never through their own door.
- The screens have no door. Only `app/router.js` opens them, straight from the view
  file, so that each is downloaded when it is first shown.
- `"sideEffects"` in `frontend/package.json` lets the build skip what a door names but
  the importer does not use. Without it, a door would pull its whole package into the
  first download. A new file that does something merely by being imported must be
  listed there.
- Tests may import any file and mock the file itself, not the door.

## Less obvious placements

- **`boorus` is below `tags`.** The tag menu links to booru searches. The booru
  results and the Import card, which use tag inputs and post cards, are in `gallery`.
- **`boorus` does not import the router.** `main.js` hands it over
  (`mirrorSourcesInto`), so the ticked sources can be kept in the address.
- **A booru's post page is in `post`.** It is the same page frame as a library post.
- `boorus/importRules.js` and `boorus/htmlEntities.js` load two files the browser
  extension owns, so both clients follow the same rules.
