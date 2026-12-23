"""Tagging posts after they were saved: a queue in the database, worked off for as long as the app runs.

An account's posts wait for each other, not for everything another account has queued.
Models being loaded get their turn between two posts, as with the bulk jobs.
"""
from __future__ import annotations

import asyncio
import json
import logging
from collections import Counter
from datetime import datetime, timedelta

from sqlalchemy import delete, event, func, select, update
from sqlalchemy.dialects.sqlite import insert
from sqlalchemy.ext.asyncio import AsyncSession

from ..accounts import USE_AI, may_still, rights_now, rights_of
from ..core import async_session, record_failure
from ..models import Post, PostTag, PostTagging, Tag, User
from ..tags import process_tags_for_post
from .analysis import save_analysis_from_result
from .auto_tagger import AutoTagOptions, AutoTagResult, load_options, merge_with_existing, promote_safety
from .jobs import changeable_among, no_model_output, preflight_error
from .post_tagging import tag_post

logger = logging.getLogger(__name__)

_KEEP_DONE = timedelta(days=1)
_AFTER_FAILURE_SECONDS = 60

_turns: Counter[int] = Counter()  # by account, when it was last served
_wake = None  # wakes keep_tagging(), from whatever thread


async def tag_afterwards(db: AsyncSession, post: Post, user_id: int, profile: str | None) -> None:
    """Have a post tagged once this transaction is committed. To be called when it has its other tags.

    One that waits already, or is being tagged, keeps its place.
    """
    entry = {
        "user_id": user_id, "profile": profile, "state": "waiting", "message": None, "updated_at": datetime.utcnow(),
        "safety_before": post.safety, "tags_before": json.dumps(sorted(await _tag_names(db, post.id))),
    }
    over = PostTagging.state.in_(("done", "failed"))
    await db.execute(
        insert(PostTagging).values(post_id=post.id, **entry).on_conflict_do_update(["post_id"], set_=entry, where=over)
    )
    _start_after_commit(db)


async def queue_posts(db: AsyncSession, user: User, post_ids: list[int], profile: str | None) -> dict[int, dict]:
    """tag_afterwards() for those of these posts the user may change, new or not; returns tagging_states()."""
    # Takes SQLite's write lock although it matches nothing: the tags are as they are when it is queued.
    await db.execute(update(PostTagging).where(PostTagging.id < 0).values(state="waiting"))
    changeable = await changeable_among(db, user.id, post_ids)
    for post in (await db.scalars(select(Post).where(Post.id.in_(changeable)))).all():
        await tag_afterwards(db, post, user.id, profile)
    await db.commit()
    return await tagging_states(db, user, post_ids)


async def tagging_states(db: AsyncSession, user: User, post_ids: list[int]) -> dict[int, dict]:
    """How far it is with those of these posts the user may change. One tagged days ago has no entry any more."""
    rows = await db.scalars(
        select(PostTagging).join(Post).where(Post.id.in_(post_ids), (await rights_of(db, user)).posts)
    )
    return {entry.post_id: {"state": entry.state, "message": entry.message} for entry in rows}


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
            await _change(update(PostTagging).where(PostTagging.state == "running").values(state="waiting"))
            while True:
                while entry := await _next():
                    await _tag(entry)
                old = datetime.utcnow() - _KEEP_DONE
                await _change(delete(PostTagging).where(PostTagging.state == "done", PostTagging.updated_at < old))
                await more.wait()
                more.clear()
        except Exception as exc:  # noqa: BLE001 - the database, say; the posts still wait
            record_failure("Tagging saved posts", exc)
            await asyncio.sleep(_AFTER_FAILURE_SECONDS)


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


async def _tag(entry: PostTagging) -> None:
    """Never raises for what is wrong with this post or the models: that is told with it."""
    opts = load_options()
    try:
        async with async_session() as db:
            post = await _still_wanted(db, entry)
        if post is None:
            return await _failed(entry, "This account may not use the AI, or not change this post any more.")
        result = await tag_post(post, opts)
        if no_model_output(result):
            return await _failed(entry, preflight_error(opts) or result.error)
        async with async_session() as db:
            await _add_to_post(db, entry, result, opts)
            await db.commit()
    except Exception as exc:  # noqa: BLE001
        logger.exception("Tagging post %s failed", entry.post_id)
        await _failed(entry, str(exc) or type(exc).__name__)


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
    now = await _tag_names(db, post.id)
    taken_off = set(json.loads(entry.tags_before)) - now
    tags, categories = merge_with_existing(sorted(now), result, opts)
    added = [tag for tag in tags if tag not in now | taken_off]
    await process_tags_for_post(
        db,
        post.id,
        added,
        owner_id=post.owner_id,
        rights=await rights_now(db, entry.user_id),
        categories=categories,
        display_names=result.display_names,
    )
    if post.safety == entry.safety_before:
        post.safety = promote_safety(post.safety, result.safety, opts)
    if opts.saveSemanticAnalysis:
        await save_analysis_from_result(db, post.id, result, opts=opts, profile=entry.profile or "upload")
    if added:
        post.updated_at = datetime.utcnow()


async def _failed(entry: PostTagging, message: str | None) -> None:
    values = {"state": "failed", "message": message, "updated_at": datetime.utcnow()}
    await _change(update(PostTagging).where(PostTagging.id == entry.id).values(values))


async def _tag_names(db: AsyncSession, post_id: int) -> set[str]:
    names = select(Tag.name).join(PostTag, PostTag.c.tag_id == Tag.id).where(PostTag.c.post_id == post_id)
    return set(await db.scalars(names))
