"""What changed in an account's own library since a cursor, and in what it added to the server library."""
from typing import Any

from sqlalchemy import ColumnElement, and_, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from ..accounts import find_server_library, rights_now
from ..library import post_by_sha256
from ..models import Comment, Favorite, Note, Pool, PoolPost, Post, SyncLog, Tag


async def latest_cursor(db: AsyncSession) -> int:
    return await db.scalar(select(func.max(SyncLog.id))) or 0


async def _serialize_pool(db: AsyncSession, pool: Pool) -> dict:
    rows = await db.execute(
        select(Post.sha256)
        .join(PoolPost, PoolPost.post_id == Post.id)
        .where(PoolPost.pool_id == pool.id)
        .order_by(PoolPost.order)
    )
    shas = [r[0] for r in rows.all()]
    return {**pool.to_dict(len(shas)), "postSha256s": shas}


async def _serialize_note(db: AsyncSession, note: Note) -> dict:
    data = note.to_dict()
    sha = await db.execute(select(Post.sha256).where(Post.id == note.post_id))
    data["postSha256"] = sha.scalar()
    return data


async def _serialize_comment(db: AsyncSession, comment: Comment) -> dict:
    data = comment.to_dict()
    sha = await db.execute(select(Post.sha256).where(Post.id == comment.post_id))
    data["postSha256"] = sha.scalar()
    return data


async def added_post(db: AsyncSession, sha256: str | None, user_id: int, server_owner_id: int | None) -> Post | None:
    """The post of this file in the server library, if this account added it there."""
    if not sha256 or server_owner_id is None:
        return None
    post = await post_by_sha256(db, sha256, server_owner_id)
    return post if post is not None and post.added_by_id == user_id else None


def _changes_of(user_id: int, server_owner_id: int | None) -> ColumnElement[bool]:
    own = SyncLog.user_id == user_id
    if server_owner_id is None:
        return own
    added = select(Post.sha256).where(Post.owner_id == server_owner_id, Post.added_by_id == user_id)
    # Of a file that is gone nobody can tell any more who added it. Not everybody's phone has it; that does no harm.
    concerned = or_(SyncLog.op == "delete", SyncLog.entity_key.in_(added))
    return or_(own, and_(SyncLog.user_id == server_owner_id, SyncLog.entity_type == "post", concerned))


async def changes_since(
    db: AsyncSession, user_id: int, since: int, limit: int, *, with_additions: bool = False
) -> dict:
    """Changes with id > ``since`` in this account's library, and the new cursor.

    Several log rows for one entity are collapsed to its latest state. ``with_additions`` also gives
    the posts this account added to the server library, and names that library: a client whose posts are
    from another one, or from before it asked for them, starts over. A client has one post of a file, so
    the account's own goes first.
    """
    server = await find_server_library(db) if with_additions else None
    if server is not None and server.owner_id == user_id:
        server = None  # its posts are this account's own
    server_owner_id = server.owner_id if server else None
    rights = await rights_now(db, user_id) if server else None

    async def shown_post(sha256: str) -> dict | None:
        own = await post_by_sha256(db, sha256, user_id)
        if own is None or own.deleted_at is not None:
            added = await added_post(db, sha256, user_id, server_owner_id)
            if added is not None and (own is None or added.deleted_at is None):
                return added.to_dict(
                    user_id, shared_by=server.name, can_edit=rights.may_change(added), in_server_library=True
                )
        return own.to_dict(user_id) if own else None

    rows = (
        await db.execute(
            select(SyncLog)
            .where(SyncLog.id > since, _changes_of(user_id, server_owner_id))
            .order_by(SyncLog.id.asc())
            .limit(limit)
        )
    ).scalars().all()

    has_more = len(rows) == limit
    new_cursor = rows[-1].id if rows else since

    # Collapse to the latest op per (type, key); preserve first-seen order.
    latest: dict[tuple[str, str], str] = {}
    order: list[tuple[str, str]] = []
    for row in rows:
        k = (row.entity_type, row.entity_key)
        if k not in latest:
            order.append(k)
        latest[k] = row.op

    changes: list[dict[str, Any]] = []
    for (etype, key) in order:
        op = latest[(etype, key)]

        # One library's post may be gone while the other still has the file.
        if op == "delete" and not (etype == "post" and server):
            changes.append({"type": etype, "op": "delete", "key": key})
            continue

        # op == "upsert": resolve the current entity, else emit a tombstone.
        if etype == "post":
            post = await shown_post(key)
            if post is None:
                changes.append({"type": "post", "op": "delete", "key": key})
            else:
                changes.append({"type": "post", "op": "upsert", "key": key, "data": post})

        elif etype == "tag":
            tag = (
                await db.execute(
                    select(Tag)
                    .options(selectinload(Tag.category))
                    .where(Tag.name == key, Tag.owner_id == user_id)
                )
            ).scalars().first()
            if tag is None:
                changes.append({"type": "tag", "op": "delete", "key": key})
            else:
                changes.append({"type": "tag", "op": "upsert", "key": key, "data": tag.to_dict()})

        elif etype == "pool":
            pool = (
                await db.execute(select(Pool).where(Pool.uuid == key, Pool.owner_id == user_id))
            ).scalars().first()
            if pool is None:
                changes.append({"type": "pool", "op": "delete", "key": key})
            else:
                changes.append({"type": "pool", "op": "upsert", "key": key, "data": await _serialize_pool(db, pool)})

        elif etype == "note":
            note = (
                await db.execute(
                    select(Note).join(Post, Post.id == Note.post_id)
                    .where(Note.uuid == key, Post.owner_id == user_id)
                )
            ).scalars().first()
            if note is None:
                changes.append({"type": "note", "op": "delete", "key": key})
            else:
                changes.append({"type": "note", "op": "upsert", "key": key, "data": await _serialize_note(db, note)})

        elif etype == "comment":
            comment = (
                await db.execute(
                    select(Comment).join(Post, Post.id == Comment.post_id)
                    .where(Comment.uuid == key, Post.owner_id == user_id)
                )
            ).scalars().first()
            if comment is None:
                changes.append({"type": "comment", "op": "delete", "key": key})
            else:
                changes.append({"type": "comment", "op": "upsert", "key": key, "data": await _serialize_comment(db, comment)})

        elif etype == "favorite":
            # Each user favorites independently of who has the post.
            post = await shown_post(key)
            favorited = post is not None and post["isFavorited"]
            changes.append({
                "type": "favorite",
                "op": "upsert" if favorited else "delete",
                "key": key,
            })

    answer = {"cursor": new_cursor, "hasMore": has_more, "changes": changes}
    return {**answer, "serverLibrary": server.name if server else None} if with_additions else answer
