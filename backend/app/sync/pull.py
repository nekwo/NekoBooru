"""What changed in an account's own library since a cursor."""
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from ..library import post_by_sha256
from ..models import Comment, Favorite, Note, Pool, PoolPost, Post, SyncLog, Tag, User


async def latest_cursor(db: AsyncSession) -> int:
    return await db.scalar(select(func.max(SyncLog.id))) or 0


async def _serialize_pool(db: AsyncSession, pool: Pool) -> dict:
    # Build directly (don't call pool.to_dict(): it touches the lazy ``posts``
    # relationship, which would trigger async IO from a sync context).
    rows = await db.execute(
        select(Post.sha256)
        .join(PoolPost, PoolPost.post_id == Post.id)
        .where(PoolPost.pool_id == pool.id)
        .order_by(PoolPost.order)
    )
    shas = [r[0] for r in rows.all()]
    return {
        "id": pool.id,
        "uuid": pool.uuid,
        "name": pool.name,
        "description": pool.description,
        "postCount": len(shas),
        "createdAt": pool.created_at.isoformat() if pool.created_at else None,
        "updatedAt": pool.updated_at.isoformat() if pool.updated_at else None,
        "postSha256s": shas,
    }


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


async def changes_since(db: AsyncSession, user_id: int, since: int, limit: int) -> dict:
    """Changes with id > ``since`` in this account's library, and the new cursor.

    Several log rows for one entity are collapsed to its latest state.
    """
    # Changes logged before the library had accounts name nobody; they are the
    # history of the first account, which took that library over.
    first_account = await db.scalar(select(User.id).order_by(User.is_admin.desc(), User.id).limit(1))
    own = SyncLog.user_id == user_id
    if user_id == first_account:
        own |= SyncLog.user_id.is_(None)
    rows = (
        await db.execute(
            select(SyncLog)
            .where(SyncLog.id > since, own)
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

        if op == "delete":
            changes.append({"type": etype, "op": "delete", "key": key})
            continue

        # op == "upsert": resolve the current entity, else emit a tombstone.
        if etype == "post":
            post = await post_by_sha256(db, key, owner_ids=[user_id])
            if post is None:
                changes.append({"type": "post", "op": "delete", "key": key})
            else:
                changes.append({"type": "post", "op": "upsert", "key": key, "data": post.to_dict(user_id)})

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
            # Favorited iff a Favorite row exists for the post with this sha,
            # for this user specifically (each user favorites independently).
            post = (
                await db.execute(select(Post).where(Post.sha256 == key, Post.owner_id == user_id))
            ).scalars().first()
            favorited = False
            if post is not None:
                fav = (
                    await db.execute(
                        select(Favorite).where(Favorite.post_id == post.id, Favorite.user_id == user_id)
                    )
                ).scalars().first()
                favorited = fav is not None
            changes.append({
                "type": "favorite",
                "op": "upsert" if favorited else "delete",
                "key": key,
            })

    return {"cursor": new_cursor, "hasMore": has_more, "changes": changes}
