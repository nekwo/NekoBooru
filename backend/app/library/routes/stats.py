"""Counts and sizes of a library: the Stats page and the settings numbers."""
import os
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy import and_, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from ...accounts import get_current_user, visible_owner_ids
from ...core import async_session, get_db, settings
from ...models import Comment, Favorite, Note, Pool, Post, PostTag, Tag, TagCategory, User

router = APIRouter(prefix="/api", tags=["stats"])


class StatsResponse(BaseModel):
    total_files: int
    images: int
    gifs: int
    videos: int
    total_size: int
    total_size_formatted: str
    oldest_post: Optional[str] = None
    newest_post: Optional[str] = None
    database_size: int
    database_size_formatted: str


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


async def _resolve_stats_user(user_id: Optional[int], current_user: User, db: AsyncSession) -> User:
    """Which user's stats to compute - self by default, or (admin-only) another user via ?userId=.

    Non-admins always get their own; passing someone else's id without
    admin rights is a 403, not a silent fallback.
    """
    if user_id is None or user_id == current_user.id:
        return current_user
    if not current_user.is_admin:
        raise HTTPException(status_code=403, detail="Admin only")
    result = await db.execute(select(User).where(User.id == user_id))
    target = result.scalars().first()
    if target is None:
        raise HTTPException(status_code=404, detail="User not found")
    return target


@router.get("/settings/dashboard")
async def get_dashboard(
    userId: Optional[int] = None,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Rich library statistics for the dashboard view - this user's own library plus
    whatever's shared with them, or (admin-only, via ``userId``) another user's."""
    image_exts = ['.jpg', '.jpeg', '.png', '.webp']
    gif_exts = ['.gif']
    video_exts = ['.webm', '.mp4']

    stats_user = await _resolve_stats_user(userId, current_user, db)
    owner_ids = await visible_owner_ids(db, stats_user)
    live = (Post.deleted_at.is_(None), Post.owner_id.in_(owner_ids))
    own_posts = select(Post.id).where(*live).subquery()

    async def scalar(stmt):
        return (await db.execute(stmt)).scalar() or 0

    total_posts = await scalar(select(func.count(Post.id)).where(*live))
    images = await scalar(select(func.count(Post.id)).where(*live, Post.extension.in_(image_exts)))
    gifs = await scalar(select(func.count(Post.id)).where(*live, Post.extension.in_(gif_exts)))
    videos = await scalar(select(func.count(Post.id)).where(*live, Post.extension.in_(video_exts)))

    safe = await scalar(select(func.count(Post.id)).where(*live, Post.safety == "safe"))
    sketchy = await scalar(select(func.count(Post.id)).where(*live, Post.safety == "sketchy"))
    unsafe = await scalar(select(func.count(Post.id)).where(*live, Post.safety == "unsafe"))

    total_size = await scalar(select(func.sum(Post.file_size)).where(*live))
    oldest = (await db.execute(select(func.min(Post.created_at)).where(*live))).scalar()
    newest = (await db.execute(select(func.max(Post.created_at)).where(*live))).scalar()

    tagged_subq = select(PostTag.c.post_id).distinct().subquery()
    untagged = await scalar(
        select(func.count(Post.id)).where(*live, Post.id.not_in(select(tagged_subq.c.post_id)))
    )

    total_tags = await scalar(select(func.count(Tag.id)).where(Tag.owner_id.in_(owner_ids)))
    total_pools = await scalar(select(func.count(Pool.id)).where(Pool.owner_id.in_(owner_ids)))
    total_favorites = await scalar(select(func.count(Favorite.id)).where(Favorite.user_id == stats_user.id))
    total_comments = await scalar(
        select(func.count(Comment.id)).join(Post, Post.id == Comment.post_id).where(Post.owner_id.in_(owner_ids))
    )
    total_notes = await scalar(
        select(func.count(Note.id)).join(Post, Post.id == Note.post_id).where(Post.owner_id.in_(owner_ids))
    )

    # Uploads per month (ISO YYYY-MM), oldest first.
    month = func.strftime("%Y-%m", Post.created_at)
    uploads_rows = (
        await db.execute(
            select(month.label("m"), func.count(Post.id)).where(*live).group_by("m").order_by("m")
        )
    ).all()
    uploads_by_month = [{"month": m, "count": c} for m, c in uploads_rows if m]

    # Top tags by live usage within this user's visible posts (excludes
    # deleted posts and posts outside owner_ids).
    top_rows = (
        await db.execute(
            select(Tag.name, TagCategory.color, func.count(PostTag.c.post_id).label("n"))
            .join(PostTag, PostTag.c.tag_id == Tag.id)
            .join(own_posts, own_posts.c.id == PostTag.c.post_id)
            .outerjoin(TagCategory, TagCategory.id == Tag.category_id)
            .group_by(Tag.id)
            .order_by(func.count(PostTag.c.post_id).desc())
            .limit(25)
        )
    ).all()
    top_tags = [{"name": n, "color": c or "#808080", "count": cnt} for n, c, cnt in top_rows]

    # Tag counts per category, scoped to what this user can see. Grouped by
    # category *name* rather than id: a shared-with-me library has its own
    # independent "general"/"artist"/etc. rows, and without this a category
    # of the same name from each owner would show as a separate duplicate bar.
    cat_rows = (
        await db.execute(
            select(TagCategory.name, func.min(TagCategory.color), func.count(Tag.id))
            .outerjoin(Tag, and_(Tag.category_id == TagCategory.id, Tag.owner_id.in_(owner_ids)))
            .where(TagCategory.owner_id.in_(owner_ids))
            .group_by(TagCategory.name)
            .order_by(func.min(TagCategory.order))
        )
    ).all()
    tags_by_category = [{"name": n, "color": c, "count": cnt} for n, c, cnt in cat_rows]

    # Near-duplicate groups (identical perceptual hash) and unhashed backlog.
    dup_groups = await scalar(
        select(func.count())
        .select_from(
            select(Post.phash)
            .where(*live, Post.phash.is_not(None), Post.phash != "")
            .group_by(Post.phash)
            .having(func.count(Post.id) > 1)
            .subquery()
        )
    )
    phash_missing = await scalar(select(func.count(Post.id)).where(*live, Post.phash.is_(None)))

    db_size = os.path.getsize(settings.database_path) if settings.database_path.exists() else 0

    return {
        "totals": {
            "posts": total_posts,
            "tags": total_tags,
            "pools": total_pools,
            "favorites": total_favorites,
            "comments": total_comments,
            "notes": total_notes,
        },
        "types": {"images": images, "gifs": gifs, "videos": videos},
        "safety": {"safe": safe, "sketchy": sketchy, "unsafe": unsafe},
        "untagged": untagged,
        "totalSize": total_size,
        "totalSizeFormatted": format_size(total_size),
        "avgSize": total_size // total_posts if total_posts else 0,
        "avgSizeFormatted": format_size(total_size // total_posts) if total_posts else "0 B",
        "oldestPost": oldest.isoformat() if oldest else None,
        "newestPost": newest.isoformat() if newest else None,
        "databaseSize": db_size,
        "databaseSizeFormatted": format_size(db_size),
        "uploadsByMonth": uploads_by_month,
        "topTags": top_tags,
        "tagsByCategory": tags_by_category,
        "duplicateGroups": dup_groups,
        "phashMissing": phash_missing,
    }


@router.get("/settings/stats")
async def get_library_stats(
    userId: Optional[int] = None,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Get server statistics for this user's own library plus whatever's shared with them,
    or (admin-only, via ``userId``) another user's."""
    # Image extensions (without the dot prefix stored in DB)
    image_exts = ['.jpg', '.jpeg', '.png', '.webp']
    gif_exts = ['.gif']
    video_exts = ['.webm', '.mp4']

    stats_user = await _resolve_stats_user(userId, current_user, db)
    owner_ids = await visible_owner_ids(db, stats_user)
    owned = Post.owner_id.in_(owner_ids)

    # Count total files
    total_result = await db.execute(select(func.count(Post.id)).where(owned))
    total_files = total_result.scalar() or 0

    # Count images
    images_result = await db.execute(
        select(func.count(Post.id)).where(owned, Post.extension.in_(image_exts))
    )
    images = images_result.scalar() or 0

    # Count GIFs
    gifs_result = await db.execute(
        select(func.count(Post.id)).where(owned, Post.extension.in_(gif_exts))
    )
    gifs = gifs_result.scalar() or 0

    # Count videos
    videos_result = await db.execute(
        select(func.count(Post.id)).where(owned, Post.extension.in_(video_exts))
    )
    videos = videos_result.scalar() or 0

    # Total file size
    size_result = await db.execute(select(func.sum(Post.file_size)).where(owned))
    total_size = size_result.scalar() or 0

    # Oldest and newest posts
    oldest_result = await db.execute(
        select(func.min(Post.created_at)).where(owned)
    )
    oldest_post = oldest_result.scalar()

    newest_result = await db.execute(
        select(func.max(Post.created_at)).where(owned)
    )
    newest_post = newest_result.scalar()

    # Database file size
    db_size = 0
    if settings.database_path.exists():
        db_size = os.path.getsize(settings.database_path)

    return StatsResponse(
        total_files=total_files,
        images=images,
        gifs=gifs,
        videos=videos,
        total_size=total_size,
        total_size_formatted=format_size(total_size),
        oldest_post=oldest_post.isoformat() if oldest_post else None,
        newest_post=newest_post.isoformat() if newest_post else None,
        database_size=db_size,
        database_size_formatted=format_size(db_size),
    )


@router.get("/stats")
async def get_stats(current_user: User = Depends(get_current_user)):
    """Get database statistics for this user's own library (plus anything shared with them)."""
    async with async_session() as session:
        owner_ids = await visible_owner_ids(session, current_user)
        post_count = await session.execute(select(func.count(Post.id)).where(Post.owner_id.in_(owner_ids)))
        tag_count = await session.execute(select(func.count(Tag.id)).where(Tag.owner_id.in_(owner_ids)))
        pool_count = await session.execute(select(func.count(Pool.id)).where(Pool.owner_id.in_(owner_ids)))

        return {
            "posts": post_count.scalar() or 0,
            "tags": tag_count.scalar() or 0,
            "pools": pool_count.scalar() or 0,
        }
