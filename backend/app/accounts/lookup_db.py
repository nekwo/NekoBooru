"""Finding out who is asking, and what a visitor gets, in one trip to a worker thread.

Every request starts with the first. Over the async engine each step of a query is
its own trip (cursor, execute, fetch, close, commit), about seven of them, and
a page of thumbnails spent most of its time waiting for its turns.
"""
from __future__ import annotations

import asyncio
import threading
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from typing import TypeVar

from sqlalchemy import create_engine, event
from sqlalchemy.orm import Session as DbSession

from ..core import get_engine

T = TypeVar("T")

_WORKERS = 6
# Its own threads: the shared ones may all be busy converting videos.
_threads = ThreadPoolExecutor(max_workers=_WORKERS, thread_name_prefix="signed-in")
# However many visitors there are, the accounts here have to get to the database too.
_VISITOR_WORKERS = 4
_visitor_threads = ThreadPoolExecutor(max_workers=_VISITOR_WORKERS, thread_name_prefix="visitors")
_lock = threading.Lock()
_main_engine = None
_lookup_engine = None


def _engine():
    """A blocking engine on the database the app uses now; it closes together with the app's own."""
    global _main_engine, _lookup_engine
    main = get_engine()
    with _lock:
        if _main_engine is not main:
            _lookup_engine = create_engine(f"sqlite:///{main.url.database}", pool_size=_WORKERS + _VISITOR_WORKERS)
            event.listen(_lookup_engine, "connect", _set_up_connection)
            event.listen(main.sync_engine, "engine_disposed", _close_with(_lookup_engine))
            _main_engine = main
        return _lookup_engine


def _set_up_connection(connection, _record) -> None:
    # As core/database.py sets its own; WAL is a property of the file.
    connection.execute("PRAGMA synchronous=NORMAL")


def _close_with(lookup_engine):
    return lambda _main: lookup_engine.dispose()


async def in_lookup_session(work: Callable[[DbSession], T]) -> T:
    """Run ``work`` with a short-lived session; only for reads, and quick ones."""
    return await _in_session(_threads, work)


async def in_visitor_session(work: Callable[[DbSession], T]) -> T:
    """in_lookup_session() for what visitors look for: it may take longer, and waits for the visitors before it."""
    return await _in_session(_visitor_threads, work)


async def _in_session(threads: ThreadPoolExecutor, work: Callable[[DbSession], T]) -> T:
    def run() -> T:
        with DbSession(_engine(), expire_on_commit=False) as db:
            return work(db)

    return await asyncio.get_running_loop().run_in_executor(threads, run)
