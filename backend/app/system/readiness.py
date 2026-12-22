"""Whether this server can do its work, for whatever sends visitors to it."""
from __future__ import annotations

import asyncio
import logging
import sqlite3
from concurrent.futures import Future, ThreadPoolExecutor
from contextlib import closing
from urllib.parse import quote

from ..core import get_engine

logger = logging.getLogger(__name__)

_WAIT_SECONDS = 2
# A thread and a connection of its own: a disk that hangs then holds up one read, not one
# per question, and none that the app needs.
_thread = ThreadPoolExecutor(max_workers=1, thread_name_prefix="readiness")
_reading: Future | None = None


async def database_answers() -> bool:
    """Whether the database can be read right now; asks again only after the last read ended."""
    global _reading
    if _reading is None or _reading.done():
        _reading = _thread.submit(_read_database, get_engine().url.database)
    done, _ = await asyncio.wait({asyncio.wrap_future(_reading)}, timeout=_WAIT_SECONDS)
    return any(read.result() for read in done)


def _read_database(path: str) -> bool:
    address = quote(path.replace("\\", "/"))
    # Never makes a new, empty database where there is none.
    uri = f"file://{'' if address.startswith('/') else '/'}{address}?mode=rw"
    try:
        with closing(sqlite3.connect(uri, uri=True, timeout=1)) as connection:
            connection.execute("SELECT id FROM users LIMIT 1").fetchall()
        return True
    except sqlite3.Error as exc:
        logger.warning("The database cannot be read: %s", exc)
        return False
