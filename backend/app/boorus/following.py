"""Followed searches: what is new in them, asked about once an hour and never told to anybody.

Only the newest page is asked for. What is remembered of it is the newest post, by its date
and id there, so that the next one can tell what came after, and what the booru said of
those not seen yet. An older post that its owner publishes later is not noticed.
"""
from __future__ import annotations

import asyncio
import random
from collections import defaultdict
from datetime import datetime, timedelta

from sqlalchemy import delete, func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from ..accounts import Refusal, booru_search_enabled, in_lookup_session
from ..core import async_session, record_failure, watched
from ..models import BooruFollow, BooruNewPost, SavedBooru, User
from .saved import Saved, as_asked, posts_of, read_saved

_MOST_FOLLOWS = 50  # of one account
_LOOK_EVERY = 60
_CHECK_AFTER = 60 * 60
_LONGEST_WAIT = 24 * 60 * 60
_PAGE = 50
_MOST_NEW = 200  # kept of one search
_SERVERS_AT_ONCE = 4
_BETWEEN = 1  # seconds, for one server


async def follows_of(db: AsyncSession, user: User) -> list[dict]:
    counts = select(BooruNewPost.follow_id, func.count()).group_by(BooruNewPost.follow_id)
    own = select(BooruFollow).where(BooruFollow.owner_id == user.id)
    new = dict((await db.execute(
        counts.where(BooruNewPost.follow_id.in_(own.with_only_columns(BooruFollow.id)))
    )).tuples().all())
    return [follow.to_dict(new.get(follow.id, 0)) for follow in await db.scalars(own.order_by(BooruFollow.id))]


async def follow(user: User, booru_id: int, query: str) -> dict:
    """Follow a search from now on. One the booru does not understand is refused; one that cannot be asked is tried again."""
    query = " ".join(query.split())
    saved = await in_lookup_session(lambda db: read_saved(db, user, booru_id))
    async with async_session() as db:
        if await db.scalar(select(func.count(BooruFollow.id)).where(BooruFollow.owner_id == user.id)) >= _MOST_FOLLOWS:
            raise Refusal(409, "too_many_follows", f"You can follow {_MOST_FOLLOWS} searches. Stop following one first.")
    posts, problem = await _newest(saved, query, refuse_bad=True)
    async with async_session() as db:
        followed = BooruFollow(owner_id=user.id, booru_id=booru_id, q=query, failures=0)
        db.add(followed)
        try:
            await db.flush()
        except IntegrityError as exc:
            raise Refusal(409, "already_followed", "You follow this search already.") from exc
        await _write_down(db, followed, posts, problem)
        await db.commit()
        return followed.to_dict(0)


async def stop_following(db: AsyncSession, user: User, follow_id: int) -> bool:
    found = await db.scalar(select(BooruFollow).where(BooruFollow.id == follow_id, BooruFollow.owner_id == user.id))
    if found is None:
        return False
    await db.delete(found)
    await db.commit()
    return True


async def new_posts(db: AsyncSession, user: User, page: int, limit: int) -> dict:
    """The latest found first, each with ``follow``, the search that found it, and ``booru``, the source it is on."""
    own = (
        select(BooruNewPost.post, BooruFollow.id, BooruFollow.booru_id)
        .join(BooruFollow, BooruFollow.id == BooruNewPost.follow_id)
        .where(BooruFollow.owner_id == user.id)
    )
    total = await db.scalar(select(func.count()).select_from(own.subquery()))
    found = await db.execute(own.order_by(BooruNewPost.id.desc()).offset((page - 1) * limit).limit(limit))
    return {
        "posts": [{**post, "follow": follow_id, "booru": f"nb{booru_id}"} for post, follow_id, booru_id in found],
        "total": total,
        "page": page,
        "pages": (total + limit - 1) // limit,
    }


async def mark_seen(db: AsyncSession, user: User, follow_id: int | None) -> None:
    """``None``: everything that is new."""
    own = select(BooruFollow.id).where(BooruFollow.owner_id == user.id)
    if follow_id is not None:
        own = own.where(BooruFollow.id == follow_id)
    await db.execute(delete(BooruNewPost).where(BooruNewPost.follow_id.in_(own)))
    await db.commit()


async def check_loop() -> None:
    """Runs as long as the app does."""
    while True:
        try:
            await check_due()
        except Exception as exc:  # noqa: BLE001 - tried again the next time
            record_failure("Looking for new posts in followed searches", exc)
        await asyncio.sleep(_LOOK_EVERY)


async def check_due() -> None:
    """Ask every search whose turn it is, those on one server one after the other."""
    if not booru_search_enabled():
        return
    async with async_session() as db:
        due = await db.execute(
            select(BooruFollow.id, BooruFollow.q, SavedBooru)
            .join(SavedBooru, SavedBooru.id == BooruFollow.booru_id)
            .join(User, User.id == BooruFollow.owner_id)
            .where(BooruFollow.next_check_at <= datetime.utcnow(), User.is_active.is_(True), User.can_browse_boorus.is_(True))
            .order_by(BooruFollow.next_check_at)
        )
        by_server: dict[str, list[tuple[int, str, Saved]]] = defaultdict(list)
        for follow_id, query, booru in due.tuples():
            by_server[booru.origin].append((follow_id, query, as_asked(booru)))
    servers = asyncio.Semaphore(_SERVERS_AT_ONCE)

    async def ask_all(searches: list[tuple[int, str, Saved]]) -> None:
        async with servers:
            for follow_id, query, saved in searches:
                await watched("Looking for new posts in a followed search", _check(follow_id, query, saved))
                await asyncio.sleep(_BETWEEN)

    await asyncio.gather(*map(ask_all, by_server.values()))


async def _check(follow_id: int, query: str, saved: Saved) -> None:
    posts, problem = await _newest(saved, query)
    async with async_session() as db:
        followed = await db.get(BooruFollow, follow_id)
        if followed is not None:  # not removed meanwhile
            await _write_down(db, followed, posts, problem)
            await db.commit()


async def _newest(saved: Saved, query: str, *, refuse_bad: bool = False) -> tuple[list[dict], str | None]:
    """The posts, or none and why."""
    try:
        return (await posts_of(saved, query, 1, _PAGE, "date", "desc"))["posts"], None
    except Refusal as exc:
        if refuse_bad and exc.status_code == 400:
            raise
        return [], str(exc)


async def _write_down(db: AsyncSession, followed: BooruFollow, posts: list[dict], problem: str | None) -> None:
    now = datetime.utcnow()
    followed.problem = problem
    followed.failures = followed.failures + 1 if problem else 0
    wait = min(_CHECK_AFTER * 2 ** min(followed.failures, 5), _LONGEST_WAIT)
    followed.next_check_at = now + timedelta(seconds=wait * random.uniform(0.9, 1.1))
    if problem:
        return
    known = None if followed.checked_at is None else (followed.newest_date or "", followed.newest_id or 0)
    followed.checked_at = now
    # One dated in the future waits: it would hide whatever comes before it.
    came = {(post["createdAt"] or "", post["id"]): post for post in posts if (post["createdAt"] or "") <= now.isoformat()}
    if known is not None:
        there = set(await db.scalars(select(BooruNewPost.post_id).where(BooruNewPost.follow_id == followed.id)))
        for when in sorted(when for when in came if when > known and when[1] not in there):
            db.add(BooruNewPost(follow_id=followed.id, post_id=when[1], post=came[when]))
        await db.flush()
        of_this = select(BooruNewPost.id).where(BooruNewPost.follow_id == followed.id)
        kept = of_this.order_by(BooruNewPost.id.desc()).limit(_MOST_NEW)
        await db.execute(delete(BooruNewPost).where(BooruNewPost.id.in_(of_this), BooruNewPost.id.not_in(kept)))
    followed.newest_date, followed.newest_id = max([known or ("", 0), *came])
