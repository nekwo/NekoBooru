#!/usr/bin/env python
"""Seed character -> copyright tag implications from booru metadata.

CL Tagger's character head is far stronger than its copyright head: on a sample
image it identified ``c.c.`` at 57% while the correct ``code_geass`` scored
44.9% and fell below the threshold, beaten by an unrelated copyright at 68.9%.
A character's series is a fact rather than a prediction, so the reliable signal
can supply what the weak one misses.

NekoBooru already expands tag implications on every write (see
``app/tags/apply.py``), so an implication ``c.c. -> code_geass`` fixes this
for every future post without touching thresholds or adding noise.

The series comes from the lookup auto-tagging uses (``app/boorus/copyrights.py``):
Danbooru's related tags first, then what most of the character's Safebooru posts
carry.

Run with the project venv. Dry run by default; nothing is written until
``--apply``:

    venv\\Scripts\\python.exe seed_tag_implications.py
    venv\\Scripts\\python.exe seed_tag_implications.py --apply

Ambiguous characters are skipped rather than guessed: a missing copyright is a
small annoyance, a confidently wrong one is worse and you would never spot it.
"""
from __future__ import annotations

import argparse
import sqlite3
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent / "backend"))


def db_path_from_config() -> Path:
    """Resolve the live database path from the backend settings."""
    from app.core import settings  # type: ignore

    return Path(settings.database_path)


def character_tags(con: sqlite3.Connection) -> list[tuple[int, str, str | None]]:
    rows = con.execute(
        """
        SELECT t.id, t.name, t.display_name FROM tags t
        JOIN tag_categories c ON c.id = t.category_id
        WHERE c.name = 'character'
        ORDER BY t.usage_count DESC, t.name
        """
    ).fetchall()
    return [(int(r[0]), str(r[1]), r[2]) for r in rows]


def existing_implications(con: sqlite3.Connection) -> set[int]:
    return {int(r[0]) for r in con.execute("SELECT antecedent_id FROM tag_implications").fetchall()}


def tag_id_for(con: sqlite3.Connection, name: str) -> int | None:
    row = con.execute("SELECT id FROM tags WHERE name = ?", (name,)).fetchone()
    return int(row[0]) if row else None


def copyright_category_id(con: sqlite3.Connection) -> int | None:
    row = con.execute("SELECT id FROM tag_categories WHERE name = 'copyright'").fetchone()
    return int(row[0]) if row else None


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--apply", action="store_true", help="write the implications (default is a dry run)")
    parser.add_argument("--min-confidence", type=float, default=0.8,
                        help="minimum share of the character's posts carrying the copyright (default 0.8)")
    parser.add_argument("--limit", type=int, default=0, help="only process the first N character tags")
    parser.add_argument("--delay", type=float, default=0.5, help="seconds between characters (default 0.5)")
    args = parser.parse_args()

    from app.boorus import copyrights_for_characters  # type: ignore

    db = db_path_from_config()
    if not db.exists():
        print(f"Database not found: {db}", file=sys.stderr)
        return 1
    con = sqlite3.connect(str(db), timeout=30)
    try:
        characters = character_tags(con)
        if args.limit:
            characters = characters[: args.limit]
        already = existing_implications(con)
        copyright_id = copyright_category_id(con)

        print(f"Database   : {db}")
        print(f"Characters : {len(characters)}")
        print(f"Mode       : {'APPLY' if args.apply else 'dry run (nothing will be written)'}")
        print(f"Confidence : >= {args.min_confidence:.0%}\n")

        accepted: list[tuple[str, str]] = []
        skipped: list[tuple[str, str]] = []

        for index, (tag_id, name, display_name) in enumerate(characters, start=1):
            if tag_id in already:
                skipped.append((name, "already has an implication"))
                continue
            print(f"[{index}/{len(characters)}] {name}")
            found = copyrights_for_characters(
                [name],
                display_names={name: display_name} if display_name else None,
                min_confidence=args.min_confidence,
            )
            if name in found:
                accepted.append((name, found[name]))
                print(f"    -> {found[name]}")
            else:
                skipped.append((name, "no series found with enough confidence"))
            time.sleep(max(0.0, args.delay))

        print(f"\n{'=' * 62}")
        print(f"Proposed implications: {len(accepted)}   skipped: {len(skipped)}")
        print("=" * 62)
        for name, copyright_name in accepted:
            print(f"  {name:38} -> {copyright_name}")
        if skipped:
            print("\nSkipped:")
            for name, reason in skipped[:40]:
                print(f"  {name:38}    {reason}")
            if len(skipped) > 40:
                print(f"  ... and {len(skipped) - 40} more")

        if not args.apply:
            print("\nDry run - nothing written. Re-run with --apply to insert these.")
            return 0

        written = 0
        for name, copyright_name in accepted:
            antecedent = tag_id_for(con, name)
            consequent = tag_id_for(con, copyright_name)
            if consequent is None:
                # The copyright is not in the library yet; create it so the
                # implication has something to point at, categorised properly.
                cur = con.execute(
                    "INSERT INTO tags (name, category_id, usage_count) VALUES (?, ?, 0)",
                    (copyright_name, copyright_id),
                )
                consequent = int(cur.lastrowid)
            if antecedent is None or consequent is None or antecedent == consequent:
                continue
            exists = con.execute(
                "SELECT 1 FROM tag_implications WHERE antecedent_id = ? AND consequent_id = ?",
                (antecedent, consequent),
            ).fetchone()
            if exists:
                continue
            con.execute(
                "INSERT INTO tag_implications (antecedent_id, consequent_id) VALUES (?, ?)",
                (antecedent, consequent),
            )
            written += 1
        con.commit()
        print(f"\nWrote {written} implications.")
        print("They apply to future tag writes; re-tag existing posts to backfill.")
        return 0
    finally:
        con.close()


if __name__ == "__main__":
    raise SystemExit(main())
