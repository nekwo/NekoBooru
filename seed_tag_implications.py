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

Tags belong to one account's library, so a run works on one account. Name it
with ``--user`` when there is more than one.

Run with the project venv. Dry run by default; nothing is written until
``--apply``:

    venv\\Scripts\\python.exe seed_tag_implications.py --user me
    venv\\Scripts\\python.exe seed_tag_implications.py --user me --apply

Ambiguous characters are skipped rather than guessed: a missing copyright is a
small annoyance, a confidently wrong one is worse and you would never spot it.
"""
from __future__ import annotations

import argparse
import asyncio
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent / "backend"))


async def library_owner(db, username: str | None):
    """The account to work on, or None after saying why there is no clear one."""
    from sqlalchemy import select

    from app.models import User  # type: ignore

    users = (await db.execute(select(User).order_by(User.id))).scalars().all()
    if username is None and len(users) == 1:
        return users[0]
    owner = next((user for user in users if user.username == username), None)
    if owner is None:
        problem = f"No account is named {username}." if username else "Name the account with --user."
        print(f"{problem} Accounts: {', '.join(user.username for user in users) or 'none'}", file=sys.stderr)
    return owner


async def characters_without_series(db, owner_id: int) -> list:
    """The account's character tags that imply nothing yet, most used first."""
    from sqlalchemy import select

    from app.models import Tag, TagCategory, TagImplication  # type: ignore

    result = await db.execute(
        select(Tag)
        .join(TagCategory, TagCategory.id == Tag.category_id)
        .where(
            Tag.owner_id == owner_id,
            TagCategory.name == "character",
            Tag.id.not_in(select(TagImplication.antecedent_id)),
        )
        .order_by(Tag.usage_count.desc(), Tag.name)
    )
    return list(result.scalars().all())


async def series_tag(db, owner_id: int, booru_name: str):
    """The account's own tag for a series, following its aliases; created when it has none."""
    from sqlalchemy import select

    from app.core import normalize_tag, qualified_display_name  # type: ignore
    from app.models import Tag, TagAlias, TagCategory  # type: ignore

    name = normalize_tag(booru_name)
    aliased = select(TagAlias.target_id).where(TagAlias.owner_id == owner_id, TagAlias.alias_name == name)
    tag = (await db.execute(select(Tag).where(Tag.id.in_(aliased)))).scalars().first()
    if tag is None:
        tag = (await db.execute(select(Tag).where(Tag.owner_id == owner_id, Tag.name == name))).scalars().first()
    if tag is None:
        category = select(TagCategory.id).where(TagCategory.owner_id == owner_id, TagCategory.name == "copyright")
        tag = Tag(
            owner_id=owner_id,
            name=name,
            display_name=qualified_display_name(booru_name),
            category_id=(await db.execute(category)).scalar_one(),
        )
        db.add(tag)
        await db.flush()
    return tag


async def seed(args: argparse.Namespace) -> int:
    from app.boorus import copyrights_for_characters  # type: ignore
    from app.core import async_session, settings  # type: ignore
    from app.models import TagImplication  # type: ignore
    from app.startup import init_db  # type: ignore

    if not settings.database_path.exists():
        print(f"Database not found: {settings.database_path}", file=sys.stderr)
        return 1
    if args.apply:
        # Migrates the database if the app has not yet, and logs new tags for sync.
        await init_db()

    async with async_session() as db:
        owner = await library_owner(db, args.user)
        if owner is None:
            return 1
        characters = await characters_without_series(db, owner.id)
    if args.limit:
        characters = characters[: args.limit]

    print(f"Database   : {settings.database_path}")
    print(f"Account    : {owner.username}")
    print(f"Characters : {len(characters)} without an implication")
    print(f"Mode       : {'APPLY' if args.apply else 'dry run (nothing will be written)'}")
    print(f"Confidence : >= {args.min_confidence:.0%}\n")

    accepted = []
    skipped = []
    for index, tag in enumerate(characters, start=1):
        print(f"[{index}/{len(characters)}] {tag.name}")
        series = copyrights_for_characters(
            [tag.name],
            display_names={tag.name: tag.display_name} if tag.display_name else None,
            min_confidence=args.min_confidence,
        ).get(tag.name)
        if series:
            accepted.append((tag, series))
            print(f"    -> {series}")
        else:
            skipped.append(tag.name)
        time.sleep(max(0.0, args.delay))

    print(f"\n{'=' * 62}")
    print(f"Proposed implications: {len(accepted)}   skipped: {len(skipped)}")
    print("=" * 62)
    for tag, series in accepted:
        print(f"  {tag.name:38} -> {series}")
    if skipped:
        print("\nNo series found with enough confidence:")
        for name in skipped[:40]:
            print(f"  {name}")
        if len(skipped) > 40:
            print(f"  ... and {len(skipped) - 40} more")

    if not args.apply:
        print("\nDry run - nothing written. Re-run with --apply to insert these.")
        return 0

    written = 0
    async with async_session() as db:
        for tag, series in accepted:
            consequent = await series_tag(db, owner.id, series)
            if consequent.id == tag.id:
                continue
            db.add(TagImplication(antecedent_id=tag.id, consequent_id=consequent.id))
            written += 1
        await db.commit()
    print(f"\nWrote {written} implications.")
    print("They apply to future tag writes; re-tag existing posts to backfill.")
    return 0


async def run(args: argparse.Namespace) -> int:
    from app.core import get_engine  # type: ignore

    try:
        return await seed(args)
    finally:
        await get_engine().dispose()


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--user", help="the account whose tags to work on (needed when there is more than one)")
    parser.add_argument("--apply", action="store_true", help="write the implications (default is a dry run)")
    parser.add_argument("--min-confidence", type=float, default=0.8,
                        help="minimum share of the character's posts carrying the copyright (default 0.8)")
    parser.add_argument("--limit", type=int, default=0, help="only process the first N character tags")
    parser.add_argument("--delay", type=float, default=0.5, help="seconds between characters (default 0.5)")
    return asyncio.run(run(parser.parse_args()))


if __name__ == "__main__":
    raise SystemExit(main())
