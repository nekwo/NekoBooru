"""Imports that take longer than a proxy waits for an answer: they go on, and are asked for by their id.

Kept in memory only: as before, an import ends with the server.
"""
from __future__ import annotations

import asyncio
import time
import uuid
from collections.abc import Coroutine
from dataclasses import dataclass

from fastapi import HTTPException

from ..core import settings, unexpected

# CDNs give up after 100 seconds, some proxies after 30.
_ANSWER_WITHIN_SECONDS = 20
# For how long the outcome can be asked for, by a client that lost its connection too.
_KEPT_SECONDS = 30 * 60


@dataclass
class _Import:
    owner_id: int
    task: asyncio.Task
    ended: float | None = None

    def end(self, task: asyncio.Task) -> None:
        self.ended = time.monotonic()
        if not task.cancelled():
            task.exception()  # seen, though nobody may ask for it


_imports: dict[str, _Import] = {}


def refuse_too_many_imports(owner_id: int) -> None:
    """Raise when as many imports of this account go on or wait their turn as it may have unfinished uploads."""
    unfinished = sum(one.owner_id == owner_id and one.ended is None for one in _imports.values())
    if unfinished >= settings.max_unfinished_upload_jobs:
        message = f"{unfinished} downloads of yours are waiting or under way already. Wait until some of them are done."
        raise HTTPException(status_code=429, detail={"code": "too_many_jobs", "message": message})


async def now_or_later(owner_id: int, importing: Coroutine[None, None, dict]) -> tuple[str | None, dict | None]:
    """What the import returns or raises when it is quick; otherwise its id for outcome_of()."""
    _forget_old()
    import_id = str(uuid.uuid4())
    started = _imports[import_id] = _Import(owner_id, asyncio.create_task(importing))
    started.task.add_done_callback(started.end)
    done, _ = await asyncio.wait({started.task}, timeout=_ANSWER_WITHIN_SECONDS)
    if not done:
        return import_id, None
    _imports.pop(import_id, None)
    return None, started.task.result()


def outcome_of(import_id: str, owner_id: int) -> dict | None:
    """Whether it is done and with what: its answer, or the refusal it would have been answered with at once.

    None when this account has no such import.
    """
    found = _imports.get(import_id)
    if found is None or found.owner_id != owner_id or found.task.cancelled():
        return None
    if not found.task.done():
        return {"done": False}
    try:
        return {"done": True, "answer": found.task.result()}
    except HTTPException as exc:
        refusal = {"status": exc.status_code, "detail": exc.detail}
    except Exception as exc:
        refusal = {"status": 500, "detail": unexpected("Fetching the file", exc)}
    return {"done": True, "refusal": refusal}


def _forget_old() -> None:
    long_ago = time.monotonic() - _KEPT_SECONDS
    for import_id in [key for key, one in _imports.items() if one.ended is not None and one.ended < long_ago]:
        del _imports[import_id]


async def end_imports_of(owner_id: int) -> None:
    """Stop an account's imports, for it is leaving."""
    await _stop({key: one for key, one in _imports.items() if one.owner_id == owner_id})


async def stop_imports() -> None:
    """End the imports under way because the server is stopping."""
    await _stop(dict(_imports))


async def _stop(imports: dict[str, _Import]) -> None:
    for import_id, one in imports.items():
        _imports.pop(import_id, None)
        one.task.cancel()
    await asyncio.gather(*(one.task for one in imports.values()), return_exceptions=True)
