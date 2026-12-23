"""Knowing whether a start will change the tables, before it does."""
from __future__ import annotations

import asyncio
import logging
from functools import lru_cache

from sqlalchemy import create_engine

from ..core import Base, get_engine
from .schema import _migrate

logger = logging.getLogger(__name__)

_DEFINITIONS = "SELECT type, name, sql FROM sqlite_master WHERE sql IS NOT NULL AND name NOT LIKE 'sqlite~_%' ESCAPE '~'"


async def schema_change_pending() -> bool:
    """Whether create_schema() would change a database that has tables already."""
    async with get_engine().connect() as conn:
        definitions = tuple(map(tuple, await conn.exec_driver_sql(f"{_DEFINITIONS} ORDER BY rowid")))
    return bool(definitions) and await asyncio.to_thread(_upgrade_changes, definitions)


@lru_cache(maxsize=1)
def _upgrade_changes(definitions: tuple[tuple[str, str, str], ...]) -> bool:
    """Try the upgrade on an empty database in memory that has the same tables."""
    # Tables before what belongs to them, and first the virtual ones, which make some themselves.
    in_order = sorted(definitions, key=lambda row: (row[0] != "table", "VIRTUAL TABLE" not in row[2].upper()))
    rehearsal = create_engine("sqlite://")
    try:
        with rehearsal.connect() as conn:
            for _kind, name, sql in in_order:
                if name not in {made for _, made, _ in conn.exec_driver_sql(_DEFINITIONS)}:
                    conn.exec_driver_sql(sql)
            before = set(map(tuple, conn.exec_driver_sql(_DEFINITIONS)))
            Base.metadata.create_all(conn)
            _migrate(conn)
            return set(map(tuple, conn.exec_driver_sql(_DEFINITIONS))) != before
    except Exception as exc:  # noqa: BLE001 - one copy too many beats none
        logger.warning("Could not tell whether this start changes the database, so it is copied first: %s", exc)
        return True
    finally:
        rehearsal.dispose()
