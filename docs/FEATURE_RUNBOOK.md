# Feature runbook: adding a feature

How anything new gets into NekoBooru: a page, an endpoint, a setting, a field, a
button. It covers all four parts: the server, the web app, the extension and the
phone app.

It holds the order of work. The rules themselves live in one place each and are
only pointed at: [CLAUDE.md](../CLAUDE.md) for the whole repo,
[PACKAGE_RUNBOOK.md](PACKAGE_RUNBOOK.md) for doors, arrows and moving code, and the
three package maps ([server](backend-package-map.md), [web app](web-package-map.md),
[extension](extension-package-map.md)) for who owns what.

**Every addition takes these steps, however small.** For a new field most steps are a
glance. What is never skipped is step 1: new code goes into the module that owns its
job, behind that module's door, never loose beside it.

## Part 1 - Before any code

### 1. Find the owner

1. **Say the job in one plain sentence**, as the person using it would. "Show me which
   posts are copies" is a job; "add an endpoint for hashes" is not.
2. **Look for it.** Read the "Owns" columns of the maps, then search the code and the
   [queues](TODO.md) for the same job under another name.
3. **Take the first that fits:**
   - it exists: use it;
   - something nearly does it: widen that module's door;
   - a package owns this kind of job: a new module in that package;
   - nothing owns it: a new package, with a row in the map and a place in the order.
4. **Say who owns each fact.** The server owns what is stored and who may see it. The
   web app, the extension and the phone show it and send what the user did; they do not
   work it out again. If the server does not answer it yet, the server is widened.

If the owner is in a poor state (logic in a router, one fact kept twice), clean it
first in commits of its own, or file a row. Do not build on the flaw.

### 2. Settle the shape

Write this down before the code, in the queue row or, for something big, in a plan:

- **What the user can do**, and what they cannot.
- **Where it shows**: which screens, and what each looks like while loading, when
  empty and when it failed. Those are three different states.
- **Who may use it**: any account, the owner only, or the admin; what someone sees who a
  library is shared with; what happens while the feature is switched off.
- **The door**: the new names other packages will call, as whole operations.
- **What is stored**, where, and what ends it. A task, cache, timer or job belongs to a
  request, a job, an account or the app, and ends with it.
- **What it touches**, from the table in step 3.
- **About how big** a clean version is. It is an estimate to notice bloat by, not a quota.

**Build what was asked.** Extra options, a second behaviour or a widened list need
the owner's word; file the idea as a row instead.

**Write a plan in `docs/` first**, linked from [TODO.md](TODO.md), when it needs a new
package or new tables, opens anything to people without an account, cannot be undone
once used, or takes more than one landing. It lists the open questions, each with
the default you would take. [shared-boorus-plan.md](shared-boorus-plan.md) is an example.

### 3. Check what it touches

| If it has | It also needs |
|---|---|
| A new table or column | The model, `_add_column` or a step in `models/schema.py` so old databases upgrade, and a check on a copy of an old one |
| Something the phone should have | `sync/change_log.py`, `sync/pull.py` and `push.py`; on the phone the DTO, the entity and its mapping |
| A new endpoint | A sign-in rule (step 4) and a call in the web app's `api` package |
| A setting | A row in `settings/parts/groups/`, or search cannot find it |
| Something only an admin may do | `get_current_admin` on the server. Hiding the button is not enough |
| A link or address the user gives | The public-address check (`core/public_fetch.py`): never a plain fetch |
| A new kind of source or import | The booru rules in CLAUDE.md, shared by web app and extension |
| A new AI model | "Adding a new tagger model" in CLAUDE.md |
| An optional or heavy package | CLAUDE.md rule 4: imported inside the function, and the app starts without it |
| Work that takes more than a moment | A job with progress and a way to cancel, or a worker thread; never the event loop |
| A list | Paging, and an index the query really uses (`EXPLAIN QUERY PLAN`) |
| A change to stored files or their addresses | Browsers keep pictures for good: a new picture needs a new address (`Post.thumb_url`) |

**Then check the order.** If an open row supplies a piece this needs, or rewrites the same
files, it goes first. Claim the row before you start (CLAUDE.md, "Work tracking").

## Part 2 - Building it

### 4. The server first

Lowest package first, the endpoint last, and all of it landed or at least fixed before a
screen is built on it.

- **The logic** goes in a module of the owning package. The router only reads the request,
  calls it and turns its errors into answers.
- **Who may:** `get_current_user`, `get_current_admin` or `require_booru_search`. Reads are
  limited by `visible_owner_ids()` or `visible_to()`, writes to the user's own library.
  What someone may not see answers 404, the same as something that is not there.
- **Quick reads that a page makes often** go through `for_signed_in_user()`: one trip to
  the database. It must not write.
- **Lists are lean:** an id and what a card shows. Details come with the detail call.
- **Nothing secret in an answer or a log:** keys, tokens, and server paths for non-admins.
- **Settings and stored data keep working.** There is no need for a second way to do the
  same thing, though: when the new way replaces an old one, the old one goes in the same
  landing.

### 5. Then what people see

- **Web app:** logic in a composable or store of the owning package, the component only
  shows it. A piece two screens need goes in a package below both. Reuse `ui/` before
  making a new dialog, pager or fold-out.
- **All states:** loading, empty, failed with a way to try again, and switched off. A late
  answer for something no longer on screen is dropped.
- **Words:** plain, short, and saying what happens. A button says what it does.
- **First load:** code most visits do not need is loaded when it is first used, as the
  batch tools and the booru adapters are.
- **Extension:** it asks the server like any other client. Rules it shares with the web
  app live in `browser-extension/shared/`.
- **Phone:** it works without a connection, so say what the feature does offline. A change
  to an entity raises the database version and needs its migration in `NekoDatabase`, for
  the changes not yet synced are nowhere else; without one the app does not start.

Leaving a part out is fine when it is on purpose: file a row for it.

### 6. Tests

CLAUDE.md rule 8: the feature used as its real consumer uses it, and what must be
refused. Each one is red without the change. For most features that is one to three tests:

- it does its job, over HTTP or on the screen;
- another account, or no account, is refused;
- the one thing that would lose data or let something out.

A new package goes in its guard's list (`PACKAGES` in `tests/test_package_boundaries.py` or
`frontend/src/packageBoundaries.test.js`, `FOLDERS` in `extensionBoundaries.test.js`).

## Part 3 - Finishing

### 7. Use it

Run it and do the job as a person would, on a throwaway server (another port, every
`NEKO_*` path in a temp folder, never 8772). Look at:

- the job itself, from the screen it starts on;
- an empty library, a failing server, and an account that may not;
- a narrow window, and dark and light;
- a screen it changed, before and after;
- for anything that lists or searches: the time on a big library.

What was not tried is said, not assumed.

### 8. Land it

- **Commits:** one concern each (rule 7). Moves and clean-ups before the feature, in their
  own commits; `frontend/dist` rebuilt last, in its own.
- **Landing in slices is fine** when each slice works by itself. Nothing half-built is
  reachable from a screen.
- **Papers:** the package map when a door or package changed, `README.md` when users should
  know, the row deleted, new rows for what was found or left out.
- **Leftovers:** search once for the old name, the replaced code, unused door names.
- **Say in a few lines:** what people can do now, what was reused, widened or new, what is
  not there yet, and what was not tested.

## The short version

1. Say the job. Find its owner. Widen before adding.
2. Write down who may, where it shows, what is stored, and the door.
3. Check the table. Put lower pieces first.
4. Server, then screens. Loading, empty and failed are three states.
5. Test the job and the refusal.
6. Use it yourself. Land it in clean commits. File what is left.

## Keeping this current

- A rule stands under one heading, here or in the document it is pointed to, never twice.
- When a feature goes differently from this page for a good reason, change the page in
  the same landing.
