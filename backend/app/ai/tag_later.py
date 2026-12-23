"""Tagging posts after they were saved: a queue in the database, worked off for as long as the app runs.

An account's posts wait for each other, not for everything another account has queued.
Models being loaded get their turn between two posts, as with the bulk jobs.
"""
from __future__ import annotations

import asyncio
import json
from collections import Counter
from datetime import datetime, timedelta

from sqlalchemy import and_, delete, event, func, or_, select, update
from sqlalchemy.dialects.sqlite import insert
from sqlalchemy.ext.asyncio import AsyncSession

from ..accounts import USE_AI, may_still, rights_of
from ..core import async_session, record_failure, unexpected
from ..models import Post, PostTagging, User
from .adding import add_to_post, hold_writes, tag_names, what_is_new
from .analysis import save_analysis_from_result
from .auto_tagger import AutoTagOptions, AutoTagResult, load_options, merge_with_existing
from .jobs import changeable_among, no_model_output, nothing_can_run, preflight_error
from .post_tagging import tag_post

_KEEP_DONE = timedelta(days=1)
_AFTER_FAILURE_SECONDS = 60
# While no model can run, how long until it is looked at again: twice as long each time.
_FIRST_PAUSE_SECONDS = 15
_LONGEST_PAUSE_SECONDS = 600
# A post may be what stops the worker, and must not hold up the others for ever.
_MOST_ATTEMPTS = 3

_turns: Counter[int] = Counter()  # by account, when it was last served
_attempts: Counter[int] = Counter()  # by entry, those after which no model could run any more
_waiting_for: str | None = None  # why nothing is tagged just now
_wake = None  # wakes keep_tagging(), from whatever thread


async def tag_afterwards(db: AsyncSession, post: Post, user_id: int, profile: str | None) -> None:
    """Have a post tagged once this transaction is committed. To be called when it has its other tags.

    One that waits already, or is being tagged, keeps its place.
    """
    entry = {
        "user_id": user_id, "profile": profile, "state": "waiting", "message": None, "updated_at": datetime.utcnow(),
        "safety_before": post.safety, "tags_before": json.dumps(sorted(await tag_names(db, post.id))),
    }
    over = PostTagging.state.in_(("done", "failed"))
    await db.execute(
        insert(PostTagging).values(post_id=post.id, **entry).on_conflict_do_update(["post_id"], set_=entry, where=over)
    )
    _start_after_commit(db)


async def queue_posts(db: AsyncSession, user: User, post_ids: list[int], profile: str | None) -> dict[int, dict]:
    """tag_afterwards() for those of these posts the user may change, new or not; returns tagging_states()."""
    await hold_writes(db)  # the tags are as they are when it is queued
    changeable = await changeable_among(db, user.id, post_ids)
    for post in (await db.scalars(select(Post).where(Post.id.in_(changeable)))).all():
        await tag_afterwards(db, post, user.id, profile)
    await db.commit()
    return await tagging_states(db, user, post_ids)


async def tagging_states(db: AsyncSession, user: User, post_ids: list[int]) -> dict[int, dict]:
    """How far it is with those of these posts the user may change. One tagged days ago has no entry any more.

    The message of one that failed says why, that of one that waits what all of them wait for, if anything.
    """
    rows = await db.scalars(
        select(PostTagging).join(Post).where(Post.id.in_(post_ids), (await rights_of(db, user)).posts)
    )
    return {
        entry.post_id: {"state": entry.state, "message": _waiting_for if entry.state == "waiting" else entry.message}
        for entry in rows
    }


async def tag_again(db: AsyncSession, user: User, post_ids: list[int]) -> dict[int, dict]:
    """Queue those again that failed; returns tagging_states()."""
    await db.execute(
        update(PostTagging)
        .where(PostTagging.state == "failed", PostTagging.post_id.in_(await changeable_among(db, user.id, post_ids)))
        .values(state="waiting", message=None, user_id=user.id, updated_at=datetime.utcnow())
        .execution_options(synchronize_session=False)
    )
    _start_after_commit(db)
    await db.commit()
    return await tagging_states(db, user, post_ids)


async def keep_tagging() -> None:
    """Runs as long as the app does. What a restart cut off begins again."""
    global _wake
    loop, more = asyncio.get_running_loop(), asyncio.Event()
    _wake = lambda: loop.is_closed() or loop.call_soon_threadsafe(more.set)  # noqa: E731
    while True:
        try:
            cut_off = or_(PostTagging.state == "running", _given_up_by_an_older_version())
            await _change(update(PostTagging).where(cut_off).values(state="waiting", message=None))
            while True:
                while entry := await _next():
                    if reason := await _tag(entry):
                        await _until_a_model_can_run(reason)
                old = datetime.utcnow() - _KEEP_DONE
                await _change(delete(PostTagging).where(PostTagging.state == "done", PostTagging.updated_at < old))
                await more.wait()
                more.clear()
        except Exception as exc:  # noqa: BLE001 - the database, say; the posts still wait
            record_failure("Tagging saved posts", exc)
            await asyncio.sleep(_AFTER_FAILURE_SECONDS)


def _given_up_by_an_older_version():
    """Those failed because no model could run at the time. They are not failed for that any more, nor in these words."""
    message = PostTagging.message
    return and_(PostTagging.state == "failed", or_(
        message == "worker_unreachable",
        message.startswith("worker_error_", autoescape=True),
        message.startswith("None of the enabled models can run here:"),
    ))


async def _until_a_model_can_run(reason: str | None) -> None:
    global _waiting_for
    pause = _FIRST_PAUSE_SECONDS
    try:
        while reason:
            _waiting_for = reason
            await asyncio.sleep(pause)
            pause = min(pause * 2, _LONGEST_PAUSE_SECONDS)
            reason = await asyncio.to_thread(nothing_can_run, load_options())
    finally:
        _waiting_for = None


def _start_after_commit(db: AsyncSession) -> None:
    event.listen(db.sync_session, "after_commit", lambda _session: _wake and _wake(), once=True)


async def _change(statement) -> None:
    async with async_session() as db:
        await db.execute(statement.execution_options(synchronize_session=False))
        await db.commit()


async def _next() -> PostTagging | None:
    """The oldest post of the account that waits for its turn the longest, marked as running."""
    async with async_session() as db:
        first = select(PostTagging.user_id, func.min(PostTagging.id)).join(Post).group_by(PostTagging.user_id)
        # A deleted post waits: it may be restored.
        waiting = (await db.execute(first.where(PostTagging.state == "waiting", Post.deleted_at.is_(None)))).all()
        if not waiting:
            return None
        user_id, entry_id = min(waiting, key=lambda row: (_turns[row[0]], row[1]))
        _turns[user_id] = max(_turns.values(), default=0) + 1
        entry = await db.get(PostTagging, entry_id)
        entry.state = "running"
        await db.commit()
        return entry


async def _tag(entry: PostTagging) -> str | None:
    """Never raises for what is wrong with this post: that is told with it.

    Returns why no model can run at all, if that is so. The post then goes on waiting.
    """
    opts = load_options()
    try:
        async with async_session() as db:
            post = await _still_wanted(db, entry)
        if post is None:
            return await _failed(entry, "This account may not use the AI, or not change this post any more.")
        result = await tag_post(post, opts)
        if no_model_output(result):
            reason = await asyncio.to_thread(nothing_can_run, opts)
            if not reason:
                return await _failed(entry, preflight_error(opts) or _in_words(result.error))
            _attempts[entry.id] += 1
            if _attempts[entry.id] >= _MOST_ATTEMPTS:
                return await _failed(entry, "The AI stopped each time it looked at this post.")
            await _change(update(PostTagging).where(PostTagging.id == entry.id).values(state="waiting"))
            return reason
        async with async_session() as db:
            await _add_to_post(db, entry, result, opts)
            await db.commit()
        _attempts.pop(entry.id, None)
    except Exception as exc:  # noqa: BLE001
        await _failed(entry, unexpected(f"Tagging post #{entry.post_id}", exc))


async def _still_wanted(db: AsyncSession, entry: PostTagging) -> Post | None:
    if not await may_still(entry.user_id, USE_AI) or not await changeable_among(db, entry.user_id, [entry.post_id]):
        return None
    return await db.get(Post, entry.post_id)


async def _add_to_post(db: AsyncSession, entry: PostTagging, result: AutoTagResult, opts: AutoTagOptions) -> None:
    """As create_post() would have, except that what somebody changed since then stays as they want it."""
    done = {"state": "done", "message": None, "updated_at": datetime.utcnow()}
    # From here on nobody else can change the post.
    await db.execute(update(PostTagging).where(PostTagging.id == entry.id).values(done))
    post = await _still_wanted(db, entry)
    if post is None:  # nothing is written then, and the entry goes on waiting or is gone with the post
        await db.execute(update(PostTagging).where(PostTagging.id == entry.id).values(state="waiting"))
        return
    found, categories = merge_with_existing([], result, opts)
    added, safety = await what_is_new(
        db, post, found, result.safety, opts,
        tags_before=set(json.loads(entry.tags_before)), safety_before=entry.safety_before,
        unsafe_seen=result.unsafe_seen,
    )
    await add_to_post(
        db, post, found, added, safety,
        user_id=entry.user_id, categories=categories, display_names=result.display_names,
    )
    if opts.saveSemanticAnalysis:
        await save_analysis_from_result(db, post.id, result, opts=opts, profile=entry.profile or "upload")


def _in_words(error: str) -> str:
    if error == "worker_unreachable":
        return "The AI worker gave no answer for this post."
    if error.startswith("worker_error_"):
        return f"The AI worker answered this post with error {error.removeprefix('worker_error_')}."
    return error


async def _failed(entry: PostTagging, message: str | None) -> None:
    _attempts.pop(entry.id, None)
    values = {"state": "failed", "message": message, "updated_at": datetime.utcnow()}
    await _change(update(PostTagging).where(PostTagging.id == entry.id).values(values))
