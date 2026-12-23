"""Sharing slots for heavy work, such as downloads and conversions, between accounts."""
from __future__ import annotations

import asyncio
from collections import Counter, deque
from collections.abc import AsyncIterator, Callable
from contextlib import asynccontextmanager
from dataclasses import dataclass

from fastapi import HTTPException

# How long a request waits before it is told. Proxies give up on one after a minute or so.
_REQUEST_WAIT_SECONDS = 30
_RETRY_AFTER_SECONDS = 15


class ServerBusy(HTTPException):
    """No slot came free in time. Every route answers it the same way: 503 and when to try again."""

    def __init__(self):
        super().__init__(
            status_code=503,
            detail={
                "code": "server_busy",
                "message": "The server is busy with other downloads and conversions. Try again in a moment.",
                "retryAfter": _RETRY_AFTER_SECONDS,
            },
            headers={"Retry-After": str(_RETRY_AFTER_SECONDS)},
        )

    def __str__(self) -> str:
        """The sentence alone, for work that keeps it as text."""
        return self.detail["message"]


@dataclass(eq=False)
class _Waiting:
    called: asyncio.Future
    may_borrow: bool


class FairSlots:
    """So many jobs at a time, ``each`` of them at most for one account.

    Whoever can wait may have more than that while the slots are idle, but for one: it is there
    for the next account that comes, which would otherwise wait until somebody is done.

    A free slot goes to the waiting account that has the fewest. Between equals it
    goes round: whoever was served last waits behind the others, however many jobs
    each of them has queued. For the app's own event loop only.
    """

    def __init__(self, count: int, *, each: int | None = None):
        self._free = count
        self._each = each or count
        self._running: Counter[int | None] = Counter()
        self._waiting: dict[int | None, deque[_Waiting]] = {}
        self._turns = 0
        self._last_turn: Counter[int | None] = Counter()

    @asynccontextmanager
    async def turn(self, owner_id: int | None, *, on_wait: Callable[[], None] | None = None) -> AsyncIterator[None]:
        """Hold a slot, however long it takes to get one. ``on_wait`` is called when there is none right now."""
        await self._wait(owner_id, None, on_wait, may_borrow=True)
        try:
            yield
        finally:
            self._leave(owner_id)

    @asynccontextmanager
    async def turn_for_request(self, owner_id: int) -> AsyncIterator[None]:
        """One of the account's share while a visitor waits for the answer: raises ServerBusy rather than keep
        them for long."""
        await self._wait(owner_id, _REQUEST_WAIT_SECONDS, None, may_borrow=False)
        try:
            yield
        finally:
            self._leave(owner_id)

    async def _wait(
        self, owner_id: int | None, seconds: float | None, on_wait: Callable[[], None] | None, *, may_borrow: bool
    ) -> None:
        called = asyncio.get_running_loop().create_future()
        waiting = _Waiting(called, may_borrow)
        self._waiting.setdefault(owner_id, deque()).append(waiting)
        self._call_next()
        try:
            if on_wait is not None and not called.done():
                on_wait()
            await asyncio.wait({called}, timeout=seconds)
            if not called.done():
                raise ServerBusy()
        except BaseException:
            if called.done():  # called and cancelled at once
                self._leave(owner_id)
            else:
                self._forget(owner_id, waiting)
            raise

    def _leave(self, owner_id: int | None) -> None:
        self._running[owner_id] -= 1
        self._free += 1
        self._call_next()

    def _forget(self, owner_id: int | None, waiting: _Waiting) -> None:
        self._waiting[owner_id].remove(waiting)
        if not self._waiting[owner_id]:
            del self._waiting[owner_id]

    def _next_of(self, owner_id: int | None) -> _Waiting | None:
        waiting = self._waiting[owner_id]
        if self._running[owner_id] < self._each:
            return waiting[0]
        return next((one for one in waiting if one.may_borrow), None) if self._free > 1 else None

    def _call_next(self) -> None:
        while self._free:
            may_have_one = {owner: one for owner in self._waiting if (one := self._next_of(owner))}
            if not may_have_one:
                return
            owner_id = min(may_have_one, key=lambda owner: (self._running[owner], self._last_turn[owner]))
            waiting = may_have_one[owner_id]
            self._forget(owner_id, waiting)
            self._free -= 1
            self._running[owner_id] += 1
            self._turns += 1
            self._last_turn[owner_id] = self._turns
            waiting.called.set_result(None)
