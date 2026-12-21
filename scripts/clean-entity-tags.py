"""Repair tags left broken by undecoded HTML entities (girls_039_frontline).

    venv/Scripts/python.exe scripts/clean-entity-tags.py            preview only
    venv/Scripts/python.exe scripts/clean-entity-tags.py --apply    back up, then repair

On Linux/macOS use venv/bin/python. --skip NAME leaves one tag alone; repeat it
for more. The database is the one NekoBooru itself would open (NEKO_* overrides
included).
"""
from __future__ import annotations

import argparse
import asyncio
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))

from sqlalchemy import select  # noqa: E402

from app.config import settings  # noqa: E402
from app.database import async_session, get_engine  # noqa: E402
from app.models import User  # noqa: E402
from app.services.backup import create_backup  # noqa: E402
from app.services.entity_tag_cleanup import clean_entity_tags  # noqa: E402
from app.services.sync import register_sync_listeners  # noqa: E402


async def main() -> None:
    parser = argparse.ArgumentParser(description="Repair tags broken by undecoded HTML entities.")
    parser.add_argument("--apply", action="store_true", help="make the changes (default: preview)")
    parser.add_argument("--skip", action="append", default=[], metavar="NAME", help="leave this tag alone")
    args = parser.parse_args()
    if not Path(settings.database_path).exists():
        sys.exit(f"No database at {settings.database_path}")
    sys.stdout.reconfigure(encoding="utf-8")

    register_sync_listeners()
    try:
        if args.apply:
            print(f"Backup: {await create_backup('pre-entity-cleanup', prune=False)}")
        async with async_session() as db:
            users = (await db.execute(select(User).order_by(User.id))).scalars().all()
            for user in users:
                fixes = await clean_entity_tags(db, user.id, apply=args.apply, skip=args.skip)
                for fix in sorted(fixes, key=lambda fix: (fix.action, -fix.posts)):
                    print(f"{fix.action:6}  {fix.posts:4} posts  {fix.old}  ->  {fix.new}")
                merges = sum(fix.action == "merge" for fix in fixes)
                verb = "Applied" if args.apply else "Would apply"
                print(f"{user.username}: {verb} {merges} merges and {len(fixes) - merges} renames.")
        if not args.apply:
            print("Preview only; nothing was changed. Run again with --apply to make these changes.")
    finally:
        await get_engine().dispose()


if __name__ == "__main__":
    asyncio.run(main())
