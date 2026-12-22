"""Sharing the download and conversion slots between accounts."""
from __future__ import annotations

import asyncio
from collections import Counter, deque
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager


class FairSlots:
    """So many jobs at a time. A free slot goes to the waiting account that has the fewest.

    Between equals it goes round: whoever was served last waits behind the
    others, however many jobs each of them has queued.
    """

    def __init__(self, count: int):
        self._free = count
        self._running: Counter[int | None] = Counter()
        self._waiting: dict[int | None, deque[asyncio.Future]] = {}
        self._turns = 0
        self._last_turn: Counter[int | None] = Counter()

    @asynccontextmanager
    async def turn(self, owner_id: int | None) -> AsyncIterator[None]:
        await self._wait(owner_id)
        try:
            yield
        finally:
            self._leave(owner_id)

    async def _wait(self, owner_id: int | None) -> None:
        called = asyncio.get_running_loop().create_future()
        self._waiting.setdefault(owner_id, deque()).append(called)
        self._call_next()
        try:
            await called
        except asyncio.CancelledError:
            if not called.cancelled():  # called and cancelled at once
                self._leave(owner_id)
            raise

    def _leave(self, owner_id: int | None) -> None:
        self._running[owner_id] -= 1
        self._free += 1
        self._call_next()

    def _call_next(self) -> None:
        while self._free and self._waiting:
            owner_id = min(self._waiting, key=lambda owner: (self._running[owner], self._last_turn[owner]))
            called = self._waiting[owner_id].popleft()
            if not self._waiting[owner_id]:
                del self._waiting[owner_id]
            if called.cancelled():
                continue
            self._free -= 1
            self._running[owner_id] += 1
            self._turns += 1
            self._last_turn[owner_id] = self._turns
            called.set_result(None)
