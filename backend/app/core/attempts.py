"""Limits on guessing, and on how much one visitor asks for.

Repeated failures first get slow, then are refused, then forgotten.

An attempt is counted before it is judged, so that many at once cannot slip past, and
taken back when it turns out right:

    attempt = await take_turn((BY_ADDRESS, visitor_network(request)), (BY_NAME, name))
    ...
    attempt.succeeded()

What is no guess, only limited in number, is counted with count_request(). Where refusing
would hit whoever is in the right, for what others did, there is SpacedAttempts.

Kept in memory, for the one process the server is.
"""
from __future__ import annotations

from asyncio import sleep
from collections import OrderedDict
from collections.abc import Hashable
from dataclasses import dataclass
from math import ceil
from time import monotonic

from fastapi import HTTPException

_FIRST_WAIT = 0.5
_LONGEST_WAIT = 4.0
# How many wait for their turn at one key (half a minute at most), and at all keys together.
_MOST_WAITING = 8
_MOST_WAITING_IN_ALL = 500


class TooManyAttempts(HTTPException):
    """Refused without being judged. Every route answers it the same way: 429 and when to try again."""

    def __init__(self, retry_after: int, what: str = "attempts"):
        super().__init__(
            status_code=429,
            detail={
                "code": "too_many_attempts",
                "message": f"Too many {what}. Try again in {retry_after} second{'' if retry_after == 1 else 's'}.",
                "retryAfter": retry_after,
            },
            headers={"Retry-After": str(retry_after)},
        )


class AttemptLimit:
    """``allowed`` failures in a row per key; one is forgotten every ``forget_every`` seconds.

    The second half of them is answered ever more slowly. Refused attempts are not
    counted, so the next turn is never more than ``forget_every`` away.
    """

    def __init__(self, allowed: int, *, forget_every: float, most_keys: int = 10_000):
        self._allowed = allowed
        self._forget_every = forget_every
        self._most_keys = most_keys
        # When each key's failures will all be forgotten, the least recently counted first.
        # Hashes, so that a long key takes no more room than a short one.
        self._clean_at: OrderedDict[int, float] = OrderedDict()

    def refused_for(self, key: Hashable, now: float) -> float:
        """Seconds until this key may try again; 0 or less when it may now."""
        return (self._failures(key, now) + 1 - self._allowed) * self._forget_every

    def count(self, key: Hashable, now: float) -> None:
        self._clean_at[hash(key)] = max(now, self._clean_at.get(hash(key), now)) + self._forget_every
        self._clean_at.move_to_end(hash(key))
        if len(self._clean_at) > self._most_keys:
            self._clean_at.popitem(last=False)

    def take_back(self, key: Hashable) -> None:
        if hash(key) in self._clean_at:
            self._clean_at[hash(key)] -= self._forget_every

    def wait(self, key: Hashable, now: float) -> float:
        """How long to keep the attempt just counted waiting."""
        past_half = ceil(self._failures(key, now)) - self._allowed // 2
        return min(_FIRST_WAIT * 2 ** (past_half - 1), _LONGEST_WAIT) if past_half > 0 else 0

    def failures(self, key: Hashable) -> float:
        """How many of this key's are not forgotten yet."""
        return self._failures(key, monotonic())

    def _failures(self, key: Hashable, now: float) -> float:
        # Rounded: the time counts from some moment on, and its last digits made the tenth of ten one too many.
        return round(max(0.0, self._clean_at.get(hash(key), now) - now) / self._forget_every, 6)


class Attempt:
    """One attempt that was let through, counted as a failure until it says otherwise."""

    def __init__(self, counted: tuple[tuple[AttemptLimit, Hashable], ...]):
        self._counted = counted

    def succeeded(self) -> None:
        for limit, key in self._counted:
            limit.take_back(key)


async def take_turn(*counted: tuple[AttemptLimit, Hashable]) -> Attempt:
    """Count an attempt under each of these; raises TooManyAttempts when one of them is used up."""
    now = monotonic()
    refused_for = max(limit.refused_for(key, now) for limit, key in counted)
    if refused_for > 0:
        raise TooManyAttempts(ceil(refused_for))
    for limit, key in counted:
        limit.count(key, now)
    wait = max(limit.wait(key, now) for limit, key in counted)
    if wait:
        await sleep(wait)
    return Attempt(counted)


@dataclass(eq=False)
class _Waiting:
    key: Hashable
    failures: float  # the visitor's own, lately


class SpacedAttempts:
    """Failures under one key push the attempts that follow apart, up to 4 seconds; nobody is refused for them.

    They are judged one after the other, however many ask at once: first who has failed least
    themselves, then who came first. So guessing from many addresses stays slow, and whoever knows
    the password gets their turn before the guessers. Only while more wait than there is room for
    is somebody refused, whoever failed most.
    """

    def __init__(self, free: int, *, forget_every: float):
        self._most_counted = 2 * free
        self._limit = AttemptLimit(self._most_counted, forget_every=forget_every)
        self._next_at: dict[Hashable, float] = {}
        self._waiting: list[_Waiting] = []

    async def wait_for_turn(self, key: Hashable, failures: float) -> None:
        """Wait until this attempt may be judged; raises TooManyAttempts when there is no room to wait."""
        me = _Waiting(key, failures)
        self._waiting.append(me)
        try:
            self._make_room(key)
            while True:
                if me not in self._waiting:
                    raise TooManyAttempts(ceil(_LONGEST_WAIT))
                now = monotonic()
                wait = self._next_at.get(key, now) - now
                if wait <= 0 and me is min(self._at(key), key=lambda each: each.failures):
                    break
                await sleep(max(wait, 0.05))
        finally:
            if me in self._waiting:
                self._waiting.remove(me)
        self._count(key, now)

    def succeeded(self, key: Hashable) -> None:
        self._limit.take_back(key)

    def _count(self, key: Hashable, now: float) -> None:
        if self._limit.refused_for(key, now) <= 0:  # or the owner would be slowed for days
            self._limit.count(key, now)
        for over in [each for each, at in self._next_at.items() if at <= now]:
            del self._next_at[over]
        if apart := self._limit.wait(key, now):
            self._next_at[key] = now + apart

    def _make_room(self, key: Hashable) -> None:
        crowd = self._at(key)
        if len(crowd) <= _MOST_WAITING:
            crowd = self._waiting
            if len(crowd) <= _MOST_WAITING_IN_ALL:
                return
        # Of equals the last to come, which max() finds first when it goes backwards.
        self._waiting.remove(max(reversed(crowd), key=lambda each: each.failures))

    def _at(self, key: Hashable) -> list[_Waiting]:
        return [each for each in self._waiting if each.key == key]


def count_request(limit: AttemptLimit, key: Hashable) -> None:
    """Count a request that is fine in itself: never slowed, and refused with TooManyAttempts past the limit."""
    now = monotonic()
    refused_for = limit.refused_for(key, now)
    if refused_for > 0:
        raise TooManyAttempts(ceil(refused_for), "requests")
    limit.count(key, now)
