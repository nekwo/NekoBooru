"""What a library holds, in numbers."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime

from sqlalchemy import and_, case, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from ..accounts import visible_owner_ids
from ..core import settings
from ..media import EXTENSIONS_BY_TYPE
from ..models import Comment, Favorite, Note, Pool, Post, PostTag, Tag, TagCategory, User
from .similarity import shared_hashes


def format_size(size_bytes: int) -> str:
    """Format bytes into human readable string."""
    if size_bytes < 1024:
        return f"{size_bytes} B"
    elif size_bytes < 1024 * 1024:
        return f"{size_bytes / 1024:.1f} KB"
    elif size_bytes < 1024 * 1024 * 1024:
        return f"{size_bytes / (1024 * 1024):.1f} MB"
    else:
        return f"{size_bytes / (1024 * 1024 * 1024):.2f} GB"


def database_size() -> int:
    """The database with its write-ahead log, where recent writes stay until a checkpoint."""
    path = settings.database_path
    files = (path, path.with_name(f"{path.name}-wal"))
    return sum(file.stat().st_size for file in files if file.exists())


@dataclass
class PostTotals:
    posts: int
    images: int
    gifs: int
    videos: int
    safe: int
    sketchy: int
    unsafe: int
    unhashed: int
    size: int
    oldest: datetime | None
    newest: datetime | None


async def post_totals(db: AsyncSession, *where) -> PostTotals:
    """Count the matching posts by kind and rating, in one pass over them."""

    def matching(condition):
        return func.coalesce(func.sum(case((condition, 1), else_=0)), 0)

    row = (
        await db.execute(
            select(
                func.count(Post.id),
                *(matching(Post.extension.in_(EXTENSIONS_BY_TYPE[kind])) for kind in ("image", "gif", "video")),
                matching(Post.safety == "safe"),
                matching(Post.safety == "sketchy"),
                matching(Post.safety == "unsafe"),
                matching(Post.phash.is_(None)),
                func.coalesce(func.sum(Post.file_size), 0),
                func.min(Post.created_at),
                func.max(Post.created_at),
            ).where(*where)
        )
    ).one()
    return PostTotals(*row)


async def _scalar(db: AsyncSession, stmt) -> int:
    return (await db.execute(stmt)).scalar() or 0


async def tag_and_pool_counts(db: AsyncSession, owner_ids: list[int]) -> dict[str, int]:
    return {
        "tags": await _scalar(db, select(func.count(Tag.id)).where(Tag.owner_id.in_(owner_ids))),
        "pools": await _scalar(db, select(func.count(Pool.id)).where(Pool.owner_id.in_(owner_ids))),
    }


async def dashboard(db: AsyncSession, user: User, reader: User) -> dict:
    """The Stats page's numbers for everything ``user`` can see.

    When an admin reads somebody else's, tags are named only from libraries the admin sees too.
    """
    owner_ids = await visible_owner_ids(db, user)
    named = owner_ids
    if reader.id != user.id:
        named = sorted(set(owner_ids) & set(await visible_owner_ids(db, reader)))
    owned = Post.owner_id.in_(owner_ids)
    live = (Post.deleted_at.is_(None), owned)
    totals = await post_totals(db, *live)

    untagged = await _scalar(
        db, select(func.count(Post.id)).where(*live, Post.id.not_in(select(PostTag.c.post_id)))
    )

    # Uploads per month (ISO YYYY-MM), oldest first.
    month = func.strftime("%Y-%m", Post.created_at)
    uploads_rows = (
        await db.execute(select(month.label("m"), func.count(Post.id)).where(*live).group_by("m").order_by("m"))
    ).all()

    # Top tags within the libraries whose tags are named, without the uses on deleted posts. All uses are
    # counted from an index and those few taken off: joining every tag of every live post takes seconds.
    uses = func.count(PostTag.c.post_id).label("uses")
    of_named = PostTag.c.tag_id.in_(select(Tag.id).where(Tag.owner_id.in_(named)))
    used = select(PostTag.c.tag_id, uses).where(of_named).group_by(PostTag.c.tag_id).cte("used")
    deleted = (
        select(PostTag.c.tag_id, uses)
        .join(Post, Post.id == PostTag.c.post_id)
        .where(Post.deleted_at.is_not(None), Post.owner_id.in_(named))
        .group_by(PostTag.c.tag_id)
        .cte("deleted")
    )
    live_uses = used.c.uses - func.coalesce(deleted.c.uses, 0)
    top_rows = (
        await db.execute(
            select(Tag.name, TagCategory.color, live_uses)
            .join(used, used.c.tag_id == Tag.id)
            .outerjoin(deleted, deleted.c.tag_id == Tag.id)
            .outerjoin(TagCategory, TagCategory.id == Tag.category_id)
            .where(live_uses > 0)
            .order_by(live_uses.desc())
            .limit(25)
        )
    ).all()

    # Tag counts per category, from the same libraries. Grouped by
    # category *name* rather than id: a shared-with-me library has its own
    # independent "general"/"artist"/etc. rows, and without this a category
    # of the same name from each owner would show as a separate duplicate bar.
    category_rows = (
        await db.execute(
            select(TagCategory.name, func.min(TagCategory.color), func.count(Tag.id))
            .outerjoin(Tag, and_(Tag.category_id == TagCategory.id, Tag.owner_id.in_(named)))
            .where(TagCategory.owner_id.in_(named))
            .group_by(TagCategory.name)
            .order_by(func.min(TagCategory.order))
        )
    ).all()

    # Near-duplicate groups (identical perceptual hash).
    duplicate_groups = await _scalar(
        db, select(func.count()).select_from(shared_hashes(owner_ids).subquery())
    )

    average_size = totals.size // totals.posts if totals.posts else 0
    db_size = database_size()
    return {
        "totals": {
            "posts": totals.posts,
            **await tag_and_pool_counts(db, owner_ids),
            "favorites": await _scalar(
                db, select(func.count(Favorite.id)).where(Favorite.user_id == user.id)
            ),
            "comments": await _scalar(
                db, select(func.count(Comment.id)).join(Post, Post.id == Comment.post_id).where(owned)
            ),
            "notes": await _scalar(db, select(func.count(Note.id)).join(Post, Post.id == Note.post_id).where(owned)),
        },
        "types": {"images": totals.images, "gifs": totals.gifs, "videos": totals.videos},
        "safety": {"safe": totals.safe, "sketchy": totals.sketchy, "unsafe": totals.unsafe},
        "untagged": untagged,
        "totalSize": totals.size,
        "totalSizeFormatted": format_size(totals.size),
        "avgSize": average_size,
        "avgSizeFormatted": format_size(average_size),
        "oldestPost": totals.oldest.isoformat() if totals.oldest else None,
        "newestPost": totals.newest.isoformat() if totals.newest else None,
        "databaseSize": db_size,
        "databaseSizeFormatted": format_size(db_size),
        "uploadsByMonth": [{"month": m, "count": c} for m, c in uploads_rows if m],
        "topTags": [{"name": n, "color": c or "#808080", "count": count} for n, c, count in top_rows],
        "tagsByCategory": [{"name": n, "color": c, "count": count} for n, c, count in category_rows],
        "tagsLeftOut": len(named) < len(owner_ids),
        "duplicateGroups": duplicate_groups,
        "phashMissing": totals.unhashed,
    }
