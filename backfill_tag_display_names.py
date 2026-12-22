#!/usr/bin/env python
"""Restore the parentheses on qualified tags that were stored before they were kept.

NekoBooru flattens ``nami_(one_piece)`` to ``nami_one_piece`` so both spellings
find each other in search, and stores the readable form separately as the tag's
``display_name``. Tags written before the taggers reported that spelling have no
display name at all, so the sidebar falls back to underscores-to-spaces and
shows "nami one piece".

The parentheses cannot be recovered from the flattened name alone -
``one_piece_swimsuit`` is not ``one_piece_(swimsuit)`` - so this reads the
qualified spellings straight out of the tagger vocabularies already downloaded
under the models directory. No network, no guessing: a tag is only rewritten
when its flattened name matches a vocabulary entry exactly.

Run with the project venv. Dry run by default; nothing is written until
``--apply``:

    venv\\Scripts\\python.exe backfill_tag_display_names.py
    venv\\Scripts\\python.exe backfill_tag_display_names.py --apply

Tags that already have a display name are left alone - a spelling the user or
the source booru supplied outranks anything reconstructed here.
"""
from __future__ import annotations

import argparse
import sqlite3
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent / "backend"))


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--apply", action="store_true", help="write the display names (default is a dry run)")
    args = parser.parse_args()

    from app.core import settings  # type: ignore

    db = Path(settings.database_path)
    if not db.exists():
        print(f"Database not found: {db}", file=sys.stderr)
        return 1

    print(f"Database   : {db}")
    print("Reading tagger vocabularies:")
    from app.ai import vocabulary_names  # type: ignore

    names = vocabulary_names(print)
    if not names:
        print("\nNo tagger vocabularies are downloaded - nothing to read spellings from.")
        return 1

    con = sqlite3.connect(str(db), timeout=30)
    try:
        rows = con.execute(
            "SELECT id, name FROM tags WHERE display_name IS NULL OR display_name = ''"
        ).fetchall()
        updates: list[tuple[int, str, str]] = []
        ambiguous: list[tuple[str, list[str]]] = []
        for tag_id, name in rows:
            spellings = names.get(name)
            if not spellings:
                continue
            if len(spellings) > 1:
                # Two vocabularies put the qualifier in different places. Rare,
                # and a wrong split is worse than the plain fallback.
                ambiguous.append((name, spellings))
                continue
            display = spellings[0]
            if display != name.replace("_", " "):
                updates.append((tag_id, name, display))

        print(f"\nTags without a display name : {len(rows)}")
        print(f"Recoverable spellings       : {len(updates)}")
        print(f"Mode                        : {'APPLY' if args.apply else 'dry run (nothing will be written)'}\n")
        for _tag_id, name, display in updates[:40]:
            print(f"  {name:44} -> {display}")
        if len(updates) > 40:
            print(f"  ... and {len(updates) - 40} more")
        if ambiguous:
            print("\nSkipped as ambiguous (vocabularies disagree):")
            for name, spellings in ambiguous[:10]:
                print(f"  {name:44}    {', '.join(spellings)}")

        if not args.apply:
            print("\nDry run - nothing written. Re-run with --apply to store these.")
            return 0

        con.executemany(
            "UPDATE tags SET display_name = ? WHERE id = ? AND (display_name IS NULL OR display_name = '')",
            [(display, tag_id) for tag_id, _name, display in updates],
        )
        con.commit()
        print(f"\nWrote {len(updates)} display names.")
        return 0
    finally:
        con.close()


if __name__ == "__main__":
    raise SystemExit(main())
