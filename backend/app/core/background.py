"""Noticing when work nobody waits for goes wrong."""
from __future__ import annotations

import logging
from collections.abc import Awaitable
from datetime import datetime

logger = logging.getLogger(__name__)

# One entry for each kind of work, its latest failure; they last until the app ends.
_failures: dict[str, dict] = {}


def record_failure(what: str, exc: BaseException) -> None:
    """Log it and keep it for the diagnostics page."""
    logger.error("%s failed: %s", what, exc, exc_info=exc)
    count = _failures.get(what, {}).get("count", 0) + 1
    _failures[what] = {
        "what": what,
        "message": str(exc) or type(exc).__name__,
        "at": datetime.utcnow().isoformat(),
        "count": count,
    }


def recorded_failures() -> list[dict]:
    return [dict(failure) for failure in _failures.values()]


async def watched(what: str, work: Awaitable) -> None:
    """Await ``work``, recording it when it fails: for a task whose result nobody looks at."""
    try:
        await work
    except Exception as exc:  # noqa: BLE001 - whatever it is, it has to be seen
        record_failure(what, exc)
