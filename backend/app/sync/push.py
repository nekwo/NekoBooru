"""Applying the changes a client made while offline to an account's own library, and to what it added to the
server library."""
from datetime import datetime
from pathlib import Path
from typing import Literal, Optional

from pydantic import BaseModel
from sqlalchemy import delete, insert, select
from sqlalchemy.ext.asyncio import AsyncSession

from ..accounts import NotAllowed, Refusal, Rights, find_server_library, rights_now
from ..core import unexpected
from ..library import (
    DuplicatePost,
    NewPost,
    clear_from_cdn,
    create_post,
    has_file,
    post_by_sha256,
    restore,
    upload_for_post,
)
from ..media import MediaRefused, upload_name
from ..models import Comment, Favorite, Note, Pool, PoolPost, Post
from ..tags import replace_tags_for_post
from .pull import added_post

# SQLite allows 32,766 values in a statement.
_AT_ONCE = 10_000


class PushChange(BaseModel):
    type: str                       # post | favorite | pool | note | comment
    op: str = "upsert"              # upsert | delete
    # post
    clientId: Optional[str] = None  # client-local id, echoed back in the result
    sha256: Optional[str] = None
    contentToken: Optional[str] = None  # from a prior POST /api/uploads
    library: Optional[Literal["mine", "server"]] = None  # where a new post goes, or where the post is
    tagAfterwards: bool = False  # have the AI tag a new post once it is saved
    tags: Optional[list[str]] = None
    safety: Optional[str] = None
    source: Optional[str] = None
    # pool / note / comment stable id + linkage
    uuid: Optional[str] = None
    name: Optional[str] = None
    description: Optional[str] = None
    postSha256: Optional[str] = None
    postSha256s: Optional[list[str]] = None
    text: Optional[str] = None
    x: Optional[float] = None
    y: Optional[float] = None
    width: Optional[float] = None
    height: Optional[float] = None
    # LWW
    updatedAt: Optional[str] = None


def _parse_dt(value: Optional[str]) -> Optional[datetime]:
    if not value:
        return None
    try:
        return datetime.fromisoformat(value.replace("Z", "+00:00")).replace(tzinfo=None)
    except (ValueError, AttributeError):
        return None


async def _post_ids(db: AsyncSession, hashes: list[str], owner_id: int) -> dict[str, int]:
    """_resolve_post_id() for many posts, by their hash; without those that are not there."""
    ids: dict[str, int] = {}
    for start in range(0, len(hashes), _AT_ONCE):
        among = Post.sha256.in_(hashes[start:start + _AT_ONCE])
        rows = await db.execute(select(Post.sha256, Post.id).where(among, Post.owner_id == owner_id, has_file()))
        ids.update(rows.tuples().all())
    return ids


async def _resolve_post_id(db: AsyncSession, sha256: Optional[str], owner_id: int) -> Optional[int]:
    """Resolve a post id by sha256, scoped to this user's own library.

    Sync never operates on someone else's (even shared-with-you) content.
    """
    if not sha256:
        return None
    return (
        await db.execute(select(Post.id).where(Post.sha256 == sha256, Post.owner_id == owner_id, has_file()))
    ).scalar()


def _gone(ch: PushChange) -> dict:
    """Trying again does not help: clients go by the code, and older ones by the status."""
    return {"clientId": ch.clientId, "type": ch.type, "sha256": ch.sha256,
            "status": "error", "code": "post_gone", "message": "This post is not in the library any more."}


async def _post_to_change(db: AsyncSession, ch: PushChange, owner_id: int) -> Optional[Post]:
    """The post a change is about: this account's own or, if it says so, the one it added to the server library."""
    if not ch.sha256:
        return None
    if ch.library != "server":
        return await post_by_sha256(db, ch.sha256, owner_id)
    server = await find_server_library(db)
    post = await added_post(db, ch.sha256, owner_id, server.owner_id if server else None)
    return post if post is not None and post.deleted_at is None else None


def _library_name(post: Post, user_id: int) -> str:
    """Where a pushed file went: what is in the other one comes back only with a pull that asks for it."""
    return "mine" if post.owner_id == user_id else "server"


async def _apply_post(db: AsyncSession, ch: PushChange, owner_id: int) -> dict:
    incoming_dt = _parse_dt(ch.updatedAt)

    # Delete (soft) by sha.
    if ch.op == "delete":
        post = await _post_to_change(db, ch, owner_id)
        if post and post.deleted_at is None:
            _refuse_unless_changeable(await rights_now(db, owner_id), post)
            post.deleted_at, post.deleted_by_id = datetime.utcnow(), owner_id
            clear_from_cdn(db, post.sha256)
        return {"clientId": ch.clientId, "type": "post", "sha256": ch.sha256,
                "serverId": post.id if post else None, "status": "deleted"}

    # New content uploaded offline -> materialize from the upload token.
    if ch.contentToken:
        with upload_for_post(ch.contentToken, owner_id) as path:
            return await _add_post(db, ch, owner_id, path)

    # Metadata-only edit of an existing post (by sha), scoped to this user.
    post = await _post_to_change(db, ch, owner_id)
    if post is None or post.file_removed_at is not None:  # deleted for good
        return _gone(ch)
    rights = await rights_now(db, owner_id)
    _refuse_unless_changeable(rights, post)
    status = await _merge_post_metadata(db, post, ch, incoming_dt, rights)
    return {"clientId": ch.clientId, "type": "post", "sha256": ch.sha256,
            "serverId": post.id, "status": status}


def _refuse_unless_changeable(rights: Rights, post: Post) -> None:
    if not rights.may_change(post):
        raise NotAllowed("You cannot change posts in the server library any more.")


async def _add_post(db: AsyncSession, ch: PushChange, owner_id: int, path: Path | None) -> dict:
    if path is None:
        return {"clientId": ch.clientId, "type": "post", "status": "error",
                "message": "Invalid or expired content token"}
    new = NewPost(
        added_by_id=owner_id,
        library=ch.library,
        source_file=path,
        original_name=upload_name(ch.contentToken),
        safety=ch.safety or "safe",
        source=ch.source,
        tags=ch.tags or [],
        auto_tag=ch.tagAfterwards,
        tag_afterwards=ch.tagAfterwards,
    )
    try:
        created = await create_post(db, new)
    except DuplicatePost as exc:
        if exc.post is None:
            raise
        # Dedup: same content already present in the library it was to go to.
        # Merge metadata (LWW) and undelete, unless it is somebody else's
        # post in the server library.
        if exc.may_change:
            if exc.post.deleted_at is not None:
                await restore(db, exc.post)
            await _merge_post_metadata(db, exc.post, ch, _parse_dt(ch.updatedAt), await rights_now(db, owner_id))
        return {"clientId": ch.clientId, "type": "post", "sha256": exc.post.sha256,
                "serverId": exc.post.id, "status": "deduped", "library": _library_name(exc.post, owner_id)}
    post = created.post
    return {"clientId": ch.clientId, "type": "post", "sha256": post.sha256,
            "serverId": post.id, "status": "created", "library": _library_name(post, owner_id),
            **({"tagging": created.tagging} if created.tagging else {})}


async def _merge_post_metadata(db: AsyncSession, post: Post, ch: PushChange,
                               incoming_dt: Optional[datetime], rights: Rights) -> str:
    """Apply tags/safety/source with last-write-wins. Returns status string."""
    if incoming_dt and post.updated_at and post.updated_at > incoming_dt:
        return "conflict"  # server is newer; keep it
    changed = False
    if ch.safety is not None and ch.safety != post.safety:
        post.safety = ch.safety
        changed = True
    if ch.source is not None and ch.source != post.source:
        post.source = ch.source
        changed = True
    if ch.tags is not None:
        await replace_tags_for_post(db, post, ch.tags, rights=rights)
        changed = True
    if changed:
        post.updated_at = datetime.utcnow()
    return "updated"


async def _apply_favorite(db: AsyncSession, ch: PushChange, owner_id: int) -> dict:
    post = await _post_to_change(db, ch, owner_id)
    if post is None or post.file_removed_at is not None:
        return _gone(ch)
    fav = (
        await db.execute(select(Favorite).where(Favorite.post_id == post.id, Favorite.user_id == owner_id))
    ).scalars().first()
    if ch.op == "delete":
        if fav:
            await db.delete(fav)
        return {"type": "favorite", "sha256": ch.sha256, "status": "unfavorited"}
    if not fav:
        db.add(Favorite(post_id=post.id, user_id=owner_id))
    return {"type": "favorite", "sha256": ch.sha256, "status": "favorited"}


async def _apply_pool(db: AsyncSession, ch: PushChange, owner_id: int) -> dict:
    pool = (
        await db.execute(select(Pool).where(Pool.uuid == ch.uuid, Pool.owner_id == owner_id))
    ).scalars().first() if ch.uuid else None

    if ch.op == "delete":
        if pool:
            await db.delete(pool)
        return {"type": "pool", "uuid": ch.uuid, "status": "deleted"}

    if pool is None:
        pool = Pool(owner_id=owner_id, uuid=ch.uuid, name=ch.name or "Untitled", description=ch.description)
        db.add(pool)
        await db.flush()
    else:
        if ch.name is not None:
            pool.name = ch.name
        if ch.description is not None:
            pool.description = ch.description

    # Reconcile membership to the provided ordered sha list.
    if ch.postSha256s is not None:
        await db.execute(delete(PoolPost).where(PoolPost.pool_id == pool.id))
        ids = await _post_ids(db, ch.postSha256s, owner_id)
        there = [ids[sha] for sha in ch.postSha256s if sha in ids]
        if there:  # as plain rows: one entry in the change log for the pool, below, not one for each post
            members = [{"pool_id": pool.id, "post_id": id_, "order": order} for order, id_ in enumerate(there)]
            await db.execute(insert(PoolPost.__table__), members)
    pool.updated_at = datetime.utcnow()
    return {"type": "pool", "uuid": pool.uuid, "serverId": pool.id, "status": "upserted"}


async def _apply_note(db: AsyncSession, ch: PushChange, owner_id: int) -> dict:
    # Scoped through the owning post, same as notes.py: a note only exists on
    # a post this user owns.
    note = (
        await db.execute(
            select(Note).join(Post, Post.id == Note.post_id).where(Note.uuid == ch.uuid, Post.owner_id == owner_id)
        )
    ).scalars().first() if ch.uuid else None

    if ch.op == "delete":
        if note:
            await db.delete(note)
        return {"type": "note", "uuid": ch.uuid, "status": "deleted"}

    post_id = await _resolve_post_id(db, ch.postSha256, owner_id)
    if post_id is None and note is None:
        return {"type": "note", "uuid": ch.uuid, "status": "error", "message": "Post not found"}

    if note is None:
        note = Note(
            uuid=ch.uuid, post_id=post_id, author_id=owner_id,
            x=ch.x or 0, y=ch.y or 0, width=ch.width or 1, height=ch.height or 1,
            text=ch.text or "",
        )
        db.add(note)
    else:
        if ch.x is not None: note.x = ch.x
        if ch.y is not None: note.y = ch.y
        if ch.width is not None: note.width = ch.width
        if ch.height is not None: note.height = ch.height
        if ch.text is not None: note.text = ch.text
    return {"type": "note", "uuid": ch.uuid, "status": "upserted"}


async def _apply_comment(db: AsyncSession, ch: PushChange, owner_id: int) -> dict:
    comment = (
        await db.execute(
            select(Comment)
            .join(Post, Post.id == Comment.post_id)
            .where(Comment.uuid == ch.uuid, Post.owner_id == owner_id)
        )
    ).scalars().first() if ch.uuid else None

    if ch.op == "delete":
        if comment:
            await db.delete(comment)
        return {"type": "comment", "uuid": ch.uuid, "status": "deleted"}

    post_id = await _resolve_post_id(db, ch.postSha256, owner_id)
    if post_id is None and comment is None:
        return {"type": "comment", "uuid": ch.uuid, "status": "error", "message": "Post not found"}

    if comment is None:
        comment = Comment(uuid=ch.uuid, post_id=post_id, author_id=owner_id, text=ch.text or "")
        db.add(comment)
    else:
        if ch.text is not None:
            comment.text = ch.text
    return {"type": "comment", "uuid": ch.uuid, "status": "upserted"}


_DISPATCH = {
    "post": _apply_post,
    "favorite": _apply_favorite,
    "pool": _apply_pool,
    "note": _apply_note,
    "comment": _apply_comment,
}


async def apply_changes(db: AsyncSession, changes: list[PushChange], owner_id: int) -> list[dict]:
    """Apply each change on its own; the result of each, in order.

    ``owner_id`` is a plain number on purpose: a rollback expires every ORM
    object in the session, the signed-in user included.
    """
    results = []
    for ch in changes:
        handler = _DISPATCH.get(ch.type)
        if handler is None:
            results.append({"type": ch.type, "status": "error", "message": "Unknown type"})
            continue
        # Commit per item so one bad item doesn't roll back the whole batch.
        try:
            result = await handler(db, ch, owner_id)
            await db.commit()
            results.append(result)
        except Refusal as exc:
            await db.rollback()
            results.append({"type": ch.type, "clientId": ch.clientId, "status": "error", **exc.detail})
        except Exception as e:
            await db.rollback()
            told = isinstance(e, (DuplicatePost, MediaRefused))
            results.append({"type": ch.type, "clientId": ch.clientId, "status": "error",
                            "message": str(e) if told else unexpected(f"Syncing this {ch.type}", e)})
    return results
