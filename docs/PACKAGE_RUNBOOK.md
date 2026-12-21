# Package runbook: the target shape, extracting a package, adding a feature

How backend code moves into packages, and where new code goes. Part 1 holds each
rule once; the two procedures point at it. What the packages are, their order,
doors and progress: [backend-package-map.md](backend-package-map.md).

## Part 1 - The target shape

### Words

- **Package:** a folder directly under `backend/app/` (`media/`, `tags/`). It owns
  every part of its job: endpoints, logic and state.
- **Module:** one job inside a package, in one file or one folder.
- **Door:** the package's `__init__.py`. It imports the names outsiders use and
  lists them in `__all__`. A module that is a folder has a door of its own.

### Doors

- Code outside a package imports only from its door: `from ..media import
  create_thumbnail`, never `from ..media.thumbnails import ...`.
- A door hands out only what something outside uses today. A name nobody imports
  comes out of `__all__`.
- A door offers whole operations and plain facts, not the parts to build them
  from. Hand out `register_upload(token, path)`, not the dictionary behind it.
- No private name (`_x`) crosses a door. Rename it, or move the caller.
- Routers are not on the door. `main.py` alone imports them, from their own file.
- Inside a package, import the file directly, never the package's own door.
- Something replaced at run time (`database.engine`) is never handed out by value.
  Give the door a function that reads it when called.

### Arrows point down

- A package imports itself and packages lower in the map's order, inside functions
  too. `tests/test_package_boundaries.py` enforces this and has no exceptions.
- An import that would point up means code sits at the wrong level. In this order:
  move the caller up, move the needed code down, or move the fact both share into
  the lowest package that both may import.
- Do not get around it with a callback, a registry, an import by string or a
  "common" package. `core` is for things every package needs, not for leftovers.

### Two pieces merge only when they are one job

Sharing data, or sitting near each other, is no reason. For an exact copy, delete
one. For a near copy, the better one takes the parts only the other has, then the
other goes. Say in the commit what overlapped and what was kept.

### Nothing is left behind

- The old file is deleted in the commit that moves it. No re-export at the old path.
- Every importer is updated with it: app, tests, root scripts, `scripts/`,
  `nekobooru.spec`, `CLAUDE.md` and current docs. Finished plans keep the old paths.
- Tests use the door too, except for what only tests need
  (`app.core.database.reset_engine_for_tests`) and what they patch.
- API URLs, stored settings keys and the database do not change in a move.
- Comments say what the code does, not where it used to live.

### Tests

[CLAUDE.md](../CLAUDE.md) rule 8 applies. A move needs no new test. A door that
offers something new gets one test through that door.

### Commits

A move is its own commit, marked `MOVE:`, with import edits and nothing else.
A rewrite, a deletion of dead code and a bug fix are each separate commits.

### Bugs found on the way

File a queue row and keep moving, so that a move stays reviewable as a move. Fix at
once only what the extraction itself broke, or a security hole, in its own commit.

## Part 2 - Extract a package

One package at a time, lowest first. Two packages never move at the same time,
because both edit the same importers. Helpers may read in parallel; one lane writes.

1. **Check the order.** Does another package have to move first, or does another
   lane hold these files? If so, that goes first.
2. **Plan the modules.** List the jobs the package does and give each a file. For
   each fact it holds, name the owner. Then list every file's importers and what each
   one takes, and put the file with the job those facts belong to. A file whose
   importers want different jobs is really two files.
3. **Ask three questions.**
   - *Does it work out something another package already answers?* Delete it and ask
     the owner.
   - *Does another module do nearly this job?* Widen that one.
   - *Does any state outlive its owner?* A task, cache, lock or job belongs to a job,
     a request or the app's lifetime, and must end with it.
4. **Sort every piece** into one of four, before anything moves:
   - **Dead:** nothing running reaches it, scripts included. Delete it.
   - **Copy:** the same job exists elsewhere. Merge by the rule above.
   - **Badly built:** logic in a router, one fact kept twice, internals handed out, a
     misleading name, a cycle. Fix it behind the door in its own commit. If it is too
     big for this package's turn, file a row and move it as it is.
   - **Clean:** move it whole with `git mv`.
5. **Lower pieces first.** Anything a lower package should own moves down first.
6. **Move**, using the traps below. Write the door from the importers found in step 2.
   When a file is split, check that every old line is in one of the new files.
7. **Switch every importer** to the door.
8. **Tell the guard.** In `tests/test_package_boundaries.py`, replace the package's
   module list with its folder name and add it to `WITH_DOOR`. Outside imports
   past its door then fail.
9. **Prove it.** All backend tests pass, `app.main` starts, and the list of routes is
   the same as before, in the same order.
10. **Final sweep**, once per package, by someone who did not do the move: no old
    path is named anywhere, no door name is unused, no private name crosses, and
    everything the sort called dead or a copy is gone. Each leftover is fixed or filed.
11. **Update the map:** status, door, and anything that ended up elsewhere.

## Part 3 - Add a feature

However small: a new field, endpoint or helper goes into the package that owns its job.

1. **Find the owner.** Read the map. If a module nearly does this job, widen it.
2. **Check the direction.** If it needs a higher package, it belongs higher.
3. **Write the door name first**, as a whole operation, and only if another package
   needs it. Most features need no door change.
4. **Build it** in a module of that package, with the endpoint in its router.
5. **Test it** as its consumer uses it, plus what must be refused.

A new package needs a job no package owns, a row in the map and a place in the order.

## Traps

- **Patches that stop working.** A test that patches `app.x.y.name` works only while
  the caller looks the name up there. When an import moves from inside a function to
  the top of a file, or to a door, patch where the caller uses it. The test may still
  pass while patching nothing, so break the behaviour once to be sure.
- **Folder depth.** `Path(__file__).parents[N]` changes when a file moves deeper. A
  miss in the path module silently puts `data/`, `config/` and `models/` in the wrong
  place.
- **Import order.** `app/process_wait.py`, `app/ai_runtime_link.py` and
  `app/runtime_paths.py` run before config is loaded, so they stay directly under
  `app/`, outside every door.
- **Doors load everything behind them.** Keep AI packages imported inside functions
  (CLAUDE.md rule 4), or the base install stops starting.
- **A module and an object with one name.** `core/settings.py` beside a `settings`
  object is ambiguous. Name the file for its job: `settings_store.py`.
- **Route order.** Some paths match only because of the order routers are included.
- **The packaged app.** `nekobooru.spec` names modules as text. Only a build proves it.
- **Line endings.** Several files are CRLF. Check `git ls-files --eol` around scripted
  edits.
