# Extension package map

The scripts under `browser-extension/` are in one folder per feature. Each folder
has at most one public door and uses only folders below it. They are plain scripts
with no bundler and no build step: the scripts of one page, one content-script entry
or the service worker share a scope, so a door is a global object, not a file.
`frontend/src/extensionBoundaries.test.js` reads those lists of scripts and fails on a
use that points upwards or goes past a door, on a script listed before what it needs,
and on a path to a file that is not there. It sits with the web app's tests because it
needs their parser: `cd frontend && npx vitest run src/extensionBoundaries.test.js`.

## Folder map

Lowest first. A folder may use the ones above it in this table, never the ones
below it.

| # | Folder | Owns | Door | Uses |
|---|---|---|---|---|
| 1 | `shared` | helpers several features need, and the common stylesheet | one object per file, see below | nothing |
| 2 | `capture` | what is under the pointer in a page: the last right-click, X's media, a video frame, pasting a file, and popups placed next to the click | `NekoBooruCapture` | shared |
| 3 | `reverse-search` | sending an image to SauceNAO, IQDB, TinEye, Google Lens and trace.moe, and reading trace.moe's results | `NekoBooruReverseSearch` | shared, capture |
| 4 | `boorus` | the boorus saved on the account: the list, searching them from the menu, and opening the instance's page to add one | `NekoBooruBoorus` | shared |
| 5 | `site-import` | one-click imports from Pixiv, Danbooru, Gelbooru, Safebooru, Sankaku and other NekoBoorus | `NekoBooruSiteImport` | shared, capture, boorus |
| 6 | `upload` | the upload popup and the menu items that open it, and the window that lends an upload your sign-in to a video site | `NekoBooruUpload` | shared, capture |
| 7 | `picker` | the "insert media" popup and its menu item | `NekoBooruPicker` | shared, capture |
| 8 | `options` | the settings page | none | shared |
| 9 | `background` | the service worker's entry: the menu, passing on clicks and messages, starting the local app | none | everything but options |

```mermaid
flowchart TD
  background --> picker & upload & site-import & reverse-search
  picker & upload & site-import & reverse-search --> capture
  site-import --> boorus
  capture & boorus --> shared
  options --> shared
```

The diagram leaves out arrows already implied by a longer path. `manifest.json`,
`icons/` and `native-host/` stay at the top.

## Doors

- A door is a global object named `Neko…`, set by the folder's last script. A top-level
  name in any other script is private to its folder, although the browser would let
  everyone use it. Scripts of one folder may use each other's names freely.
- `shared` is a shelf of independent helpers, so each file has its own object and a
  page loads only the ones it needs. The web app imports `html-entities.js`,
  `booru-import-rules.js`, `server-library.js` and `tag-lookup.js` from here too.
- `boorus` is put together by the scripts a place loads: the public page has only
  `public-booru.js`, which reads an address; `saved-boorus.js` adds the list and needs
  the token; `worker.js` adds what the service worker does.
- Outsiders use the other doors in the service worker only, where `<folder>/worker.js`
  completes them. Pages and content scripts of different folders never meet in one
  scope; they send messages, which `background.js` passes to the right door.

| `shared` file | Object |
|---|---|
| `neko-auth` | `NekoAuth`: requests with the user's token, which only the saved instance gets |
| `notify` | `NekoBooruNotify`: a system notification |
| `html-entities` | `NekoBooruEntities` |
| `booru-tags` | `NekoBooruBooruTags`: recognising a booru post and reading its tags |
| `booru-lookup` | `NekoBooruBooruLookup`: asking a booru from the service worker |
| `booru-import-rules` | `NekoBooruImportRules`: the post body, merging, pacing |
| `danbooru-categories` | `NekoBooruDanbooruCategories` |
| `instagram-user` | `NekoBooruInstagram`: the account a post belongs to |
| `media-urls` | `NekoBooruMediaUrls`: what an X, trace.moe or video-platform URL says |
| `media-files` | `NekoBooruMediaFiles`: naming a file, and sending one in a message |
| `server-library` | `NekoBooruServerLibrary`: where a new post goes, and what the server's refusals mean in words |
| `server-requests` | `NekoBooruServer`: asking the instance from a page, waiting while it is busy, a refusal in words, and sending a file, in pieces when it is large |
| `library-picker` | `NekoBooruLibraryPicker`: that choice on a page, and what the account may do, kept for ten minutes |
| `tag-lookup` | `NekoBooruTagLookup`: what a tag box suggests for the letters typed so far, the library's tags first and the boorus' later |
| `tag-suggestions` | `NekoBooruTagSuggestions`: the list of tag names under a tag box |

`shared/base.css` is the common look of the upload popup, the picker and the settings
page. Each page loads its own stylesheet after it.

## Less obvious placements

- **`capture` is below `reverse-search`.** A reverse search starts from the last
  right-click and may need a video frame out of the page.
- **Opening a popup is in `capture`.** The window goes next to the last right-click.
- **The buttons on another NekoBooru's page are in `site-import`**, "Add this booru"
  included: it is one content script, and the one button only passes the click to `boorus`.
- **`saucenao-links` is in `site-import`.** It repairs SauceNAO's Sankaku links with the
  Sankaku rules that live there.
- **The trace.moe files are in `reverse-search`**, download button included: they read
  the result page of one of the search services.
- **`danbooru-categories` is in `shared`** although only the import page loads it. The web
  app has the same lookup, and both run its fixture.

## Adding or moving a script

1. Put it in the folder that owns the job, and use other folders through their door.
   If it needs a folder above, it belongs higher.
2. List it, after what it needs, wherever it runs: the page's `<script>` tags,
   `content_scripts` in `manifest.json`, `importScripts` in `background/background.js`, and the
   list `capture/worker.js` injects into tabs that were open before the extension.
3. Write a path the way its reader resolves it: relative in HTML and `require()`, from the
   extension's root everywhere else.
4. A new shared object or folder also gets a line in the guard's `FOLDERS`.

Traps:

- **Every worker script shares one scope**, so two folders cannot both declare the same
  top-level name there. The same goes for content scripts that match one page. The guard
  checks both.
- **A function passed to `executeScript({ func })` runs in the page alone.** It cannot use
  anything outside itself.
- **Storage keys, message types and menu ids do not change in a move.** Installed copies
  still hold them.
