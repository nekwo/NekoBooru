"""Regular looks at other servers, each of which is asked one thing at a time, with a pause after it."""
from __future__ import annotations

import asyncio
from collections import defaultdict
from collections.abc import Awaitable, Callable

from ..core import async_session, record_failure, watched
from .following import checks_due
from .listed import looks_due

_LOOK_EVERY = 60
_SERVERS_AT_ONCE = 4
_BETWEEN = 1  # seconds, for one server


async def check_loop() -> None:
    """Runs as long as the app does."""
    while True:
        try:
            await check_due()
        except Exception as exc:  # noqa: BLE001 - tried again the next time
            record_failure("Looking for what is new on other servers", exc)
        await asyncio.sleep(_LOOK_EVERY)


async def check_due() -> None:
    """Ask everything whose turn it is."""
    by_server: dict[str, list[Callable[[], Awaitable[None]]]] = defaultdict(list)
    async with async_session() as db:
        for origin, look in [*await checks_due(db), *await looks_due(db)]:
            by_server[origin].append(look)
    servers = asyncio.Semaphore(_SERVERS_AT_ONCE)

    async def ask_all(looks: list[Callable[[], Awaitable[None]]]) -> None:
        async with servers:
            for look in looks:
                await watched("Looking for what is new on another server", look())
                await asyncio.sleep(_BETWEEN)

    await asyncio.gather(*map(ask_all, by_server.values()))
