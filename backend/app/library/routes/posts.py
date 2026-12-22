from typing import Optional
from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from ...core import get_db, normalize_tag, settings
from ...accounts import get_current_user, visible_owner_ids
from ...models import Post, Tag, TagCategory, Favorite, User, PostTag, tag_detail_dict
from ...media import get_upload_path, remove_upload_token
from ..posts import DuplicatePost, FileInAnotherLibrary, NewPost, create_post
from ..search import search_posts
from ...tags import replace_tags_for_post
from . import posts_ai, posts_media, posts_optimize

router = APIRouter(prefix="/api", tags=["posts"])


class CreatePostRequest(BaseModel):
    contentToken: str
    safety: str = "safe"
    tags: list[str] = []
    source: Optional[str] = None
    autoTag: Optional[bool] = None
    autoTagProfile: Optional[str] = None
    # Tag metadata the client already knows, e.g. the browser extension
    # importing a booru post's own artist/character/copyright split. Keyed by
    # tag name; anything absent falls back to "general" as before.
    tagCategories: dict[str, str] = {}
    tagDisplayNames: dict[str, str] = {}


class UpdatePostRequest(BaseModel):
    safety: Optional[str] = None
    tags: Optional[list[str]] = None
    source: Optional[str] = None
    # As on create: the category/spelling a client already knows, e.g. a tag
    # picked from a remote booru suggestion that this library has never seen.
    tagCategories: dict[str, str] = {}
    tagDisplayNames: dict[str, str] = {}


class BulkDeleteRequest(BaseModel):
    postIds: list[int]


class BulkUpdateRequest(BaseModel):
    postIds: list[int]
    tagMode: Optional[str] = None
    tags: list[str] = []
    safety: Optional[str] = None


def _duplicate_post_answer(exc: DuplicatePost | FileInAnotherLibrary, current_user_id: int) -> HTTPException:
    post = exc.post if isinstance(exc, DuplicatePost) else None
    detail = {
        "code": "duplicate_post",
        "message": str(exc),
        "post": post.to_dict(current_user_id) if post else None,
        "postId": post.id if post else None,
        "postUrl": f"/post/{post.id}" if post else None,
        "sha256": exc.sha256,
    }
    if post:
        detail["deleted"] = post.deleted_at is not None
    return HTTPException(status_code=409, detail=detail)


@router.post("/posts")
async def create_post_from_upload(
    request: CreatePostRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """
    Create a new post from an uploaded file.
    Compatible with szurubooru API.
    """
    # A rollback expires current_user, and reading it afterwards would need a query outside an await.
    current_user_id = current_user.id

    temp_path = get_upload_path(request.contentToken)
    if not temp_path or not temp_path.exists():
        raise HTTPException(status_code=400, detail="Invalid or expired content token")

    owner_ids = await visible_owner_ids(db, current_user)
    new = NewPost(
        owner_id=current_user_id,
        source_file=temp_path,
        safety=request.safety,
        source=request.source,
        tags=request.tags,
        tag_categories=request.tagCategories,
        tag_display_names=request.tagDisplayNames,
        auto_tag=request.autoTag,
        auto_tag_profile=request.autoTagProfile,
    )
    try:
        created = await create_post(db, new, owner_ids)
        response = created.post.to_dict(current_user_id)
    except (DuplicatePost, FileInAnotherLibrary) as exc:
        raise _duplicate_post_answer(exc, current_user_id)
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc))
    finally:
        remove_upload_token(request.contentToken)
    if created.auto_tag_warning:
        response["autoTagWarning"] = created.auto_tag_warning
    return response


async def _serialize_post_page(db: AsyncSession, posts: list[Post], current_user_id: int) -> list[dict]:
    """Post.to_dict() for a page of posts, fetching tags and favorites as flat rows.

    A page averages ~40 tags per post; selectinload() hydrated every one as a
    Tag (plus its category) ORM object, which cost more than the search itself.
    Ordered by tag_id per post, the same order the selectinload returned.
    """
    ids = [post.id for post in posts]
    if not ids:
        return []
    details: dict[int, list[dict]] = {post_id: [] for post_id in ids}
    rows = await db.execute(
        select(
            PostTag.c.post_id, Tag.name, Tag.display_name, Tag.sankaku_name, Tag.e621_name, Tag.usage_count,
            TagCategory.name, TagCategory.color,
        )
        .select_from(PostTag)
        .join(Tag, Tag.id == PostTag.c.tag_id)
        .outerjoin(TagCategory, TagCategory.id == Tag.category_id)
        .where(PostTag.c.post_id.in_(ids))
        .order_by(PostTag.c.post_id, PostTag.c.tag_id)
    )
    for post_id, *columns in rows.all():
        details[post_id].append(tag_detail_dict(*columns))
    favorited = set(
        (
            await db.execute(
                select(Favorite.post_id).where(
                    Favorite.post_id.in_(ids), Favorite.user_id == current_user_id
                )
            )
        ).scalars().all()
    )
    return [
        post.to_dict(current_user_id, tag_details=details[post.id], is_favorited=post.id in favorited)
        for post in posts
    ]


@router.get("/posts")
async def list_posts(
    q: str = Query("", description="Search query"),
    page: int = Query(1, ge=1),
    limit: int = Query(42, ge=1, le=500),
    sort: str = Query("date"),
    order: str = Query("desc"),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """List posts with search and pagination."""
    from ...ai import load_options

    owner_ids = await visible_owner_ids(db, current_user)
    posts, total = await search_posts(
        db, q, page, limit, sort, order,
        semantic_search=load_options().semanticSearchEnabled,
        owner_ids=owner_ids,
        current_user_id=current_user.id,
    )

    return {
        "results": await _serialize_post_page(db, posts, current_user.id),
        "total": total,
        "page": page,
        "limit": limit,
        "pages": (total + limit - 1) // limit if limit > 0 else 0,
    }


@router.get("/posts/similarity/backfill")
async def get_similarity_backfill(current_user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    """This user's perceptual-hash backfill, and how many posts they can see still need one."""
    from ..similarity import backfill_status, count_missing

    owner_ids = await visible_owner_ids(db, current_user)
    return {"job": backfill_status(current_user.id), "missing": await count_missing(db, owner_ids)}


@router.post("/posts/similarity/backfill")
async def start_similarity_backfill(
    current_user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)
):
    """Compute perceptual hashes for the posts this user can see that miss one (older uploads)."""
    from ..similarity import start_backfill

    return start_backfill(current_user.id, await visible_owner_ids(db, current_user))


@router.get("/posts/duplicates")
async def list_duplicate_groups(current_user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    """Groups of posts that share an identical perceptual hash (likely dupes)."""
    from sqlalchemy import func

    owner_ids = await visible_owner_ids(db, current_user)

    dup_hashes = (
        await db.execute(
            select(Post.phash)
            .where(
                Post.phash.is_not(None), Post.phash != "", Post.deleted_at.is_(None),
                Post.owner_id.in_(owner_ids),
            )
            .group_by(Post.phash)
            .having(func.count(Post.id) > 1)
        )
    ).scalars().all()
    if not dup_hashes:
        return {"groups": []}

    rows = (
        await db.execute(
            select(Post)
            .options(selectinload(Post.tags).selectinload(Tag.category), selectinload(Post.favorites))
            .where(
                Post.phash.in_(dup_hashes), Post.deleted_at.is_(None),
                Post.owner_id.in_(owner_ids),
            )
            .order_by(Post.phash, Post.id)
        )
    ).scalars().all()
    groups: dict[str, list] = {}
    for post in rows:
        groups.setdefault(post.phash, []).append(post.to_dict(current_user.id))
    return {"groups": [{"phash": h, "posts": p} for h, p in groups.items() if len(p) > 1]}


@router.get("/posts/{post_id}/similar")
async def similar_posts(
    post_id: int,
    limit: int = Query(24, ge=1, le=100),
    max_distance: int = Query(12, ge=0, le=64),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Posts visually similar to this one (perceptual-hash nearest neighbours)."""
    from ..similarity import find_similar

    owner_ids = await visible_owner_ids(db, current_user)
    return {
        "results": await find_similar(
            db, post_id, limit=limit, max_distance=max_distance,
            owner_ids=owner_ids, current_user_id=current_user.id,
        )
    }


@router.get("/posts/{post_id}/neighbors")
async def post_neighbors(
    post_id: int,
    q: str = Query("", description="Search query (same syntax as the list)"),
    sort: str = Query("date"),
    order: str = Query("desc"),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Prev/next post ids around this one within the given filtered/sorted view.

    Powers arrow-key and on-screen navigation between posts that obeys the
    current search and sort. Returns ``{"prev": id|null, "next": id|null}``.
    """
    from ..search import get_post_neighbors

    from ...ai import load_options

    owner_ids = await visible_owner_ids(db, current_user)
    return await get_post_neighbors(
        db, post_id, q, sort, order,
        semantic_search=load_options().semanticSearchEnabled,
        owner_ids=owner_ids,
        current_user_id=current_user.id,
    )


@router.get("/posts/{post_id}")
async def get_post(post_id: int, current_user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    """Get a single post by ID."""
    owner_ids = await visible_owner_ids(db, current_user)
    result = await db.execute(
        select(Post)
        .options(selectinload(Post.tags).selectinload(Tag.category), selectinload(Post.favorites))
        .where(Post.id == post_id, Post.owner_id.in_(owner_ids))
    )
    post = result.scalars().first()

    if not post or post.deleted_at is not None:
        raise HTTPException(status_code=404, detail="Post not found")

    return post.to_dict(current_user.id)


@router.get("/posts/{post_id}/online-matches")
async def get_post_online_matches(
    post_id: int, current_user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)
):
    """Look for byte-exact copies without uploading the post anywhere."""
    owner_ids = await visible_owner_ids(db, current_user)
    result = await db.execute(
        select(Post).where(Post.id == post_id, Post.deleted_at.is_(None), Post.owner_id.in_(owner_ids))
    )
    post = result.scalars().first()
    if not post:
        raise HTTPException(status_code=404, detail="Post not found")

    file_path = settings.posts_dir / post.content_path
    if not file_path.exists():
        raise HTTPException(status_code=404, detail="Post file not found")

    from ...boorus import find_exact_online_matches

    return await find_exact_online_matches(file_path)


# Route order is part of matching; the parts' routes are included where they used to be.
router.include_router(posts_ai.router)


@router.put("/posts/{post_id}")
async def update_post(
    post_id: int,
    request: UpdatePostRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Update a post."""
    result = await db.execute(
        select(Post)
        .options(selectinload(Post.tags).selectinload(Tag.category))
        .where(Post.id == post_id, Post.owner_id == current_user.id)
    )
    post = result.scalars().first()

    if not post:
        raise HTTPException(status_code=404, detail="Post not found")

    if request.safety is not None:
        post.safety = request.safety

    if request.source is not None:
        post.source = request.source

    if request.tags is not None:
        await replace_tags_for_post(
            db,
            post,
            request.tags,
            categories=request.tagCategories or None,
            display_names=request.tagDisplayNames or None,
        )

    # Touch updated_at so the change is recorded even when only tags changed
    # (tag associations are written via Core inserts that don't fire ORM events).
    from datetime import datetime
    post.updated_at = datetime.utcnow()

    await db.commit()

    # Reload for response
    result = await db.execute(
        select(Post)
        .options(selectinload(Post.tags).selectinload(Tag.category), selectinload(Post.favorites))
        .where(Post.id == post_id)
    )
    post = result.scalars().first()
    return post.to_dict(current_user.id)


@router.post("/posts/{post_id}/restore")
async def restore_post(
    post_id: int, current_user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)
):
    """Restore a soft-deleted post so duplicate uploads can recover it."""
    result = await db.execute(
        select(Post)
        .options(selectinload(Post.tags).selectinload(Tag.category), selectinload(Post.favorites))
        .where(Post.id == post_id, Post.owner_id == current_user.id)
    )
    post = result.scalars().first()

    if not post:
        raise HTTPException(status_code=404, detail="Post not found")

    from datetime import datetime
    post.deleted_at = None
    post.updated_at = datetime.utcnow()
    await db.commit()

    result = await db.execute(
        select(Post)
        .options(selectinload(Post.tags).selectinload(Tag.category), selectinload(Post.favorites))
        .where(Post.id == post_id)
    )
    post = result.scalars().first()
    return post.to_dict(current_user.id)


@router.delete("/posts/{post_id}")
async def delete_post(
    post_id: int, current_user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)
):
    """Soft-delete a post.

    The row and its files are kept (marked with ``deleted_at``) so the deletion
    can propagate as a tombstone through the sync change log. A separate purge
    step can reclaim disk space later. Soft-deleted posts are hidden from search.
    """
    from datetime import datetime

    result = await db.execute(
        select(Post).where(Post.id == post_id, Post.owner_id == current_user.id)
    )
    post = result.scalars().first()

    if not post or post.deleted_at is not None:
        raise HTTPException(status_code=404, detail="Post not found")

    post.deleted_at = datetime.utcnow()
    await db.commit()

    return {"success": True}


@router.post("/posts/bulk-delete")
async def bulk_delete_posts(
    request: BulkDeleteRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Soft-delete many posts in one transaction (multi-select editing).

    Mirrors :func:`delete_post`: each row is marked with ``deleted_at`` (kept for
    sync tombstones), committed together so the change log captures every one.
    """
    from datetime import datetime

    if not request.postIds:
        return {"deleted": 0}

    result = await db.execute(
        select(Post).where(
            Post.id.in_(request.postIds), Post.deleted_at.is_(None), Post.owner_id == current_user.id
        )
    )
    posts = list(result.scalars().all())
    now = datetime.utcnow()
    for post in posts:
        post.deleted_at = now
    await db.commit()
    return {"deleted": len(posts)}


@router.post("/posts/bulk-update")
async def bulk_update_posts(
    request: BulkUpdateRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Apply scoped batch edits to selected posts.

    Supported tag modes:
    - add: append tags, preserving existing tags
    - remove: remove listed tags
    - replace: replace the full tag set with the listed tags
    - clear: remove every tag
    """
    from datetime import datetime

    if not request.postIds:
        return {"updated": 0}

    tag_mode = (request.tagMode or "").strip().lower()
    if tag_mode and tag_mode not in {"add", "remove", "replace", "clear"}:
        raise HTTPException(status_code=400, detail="Unsupported tag mode")
    if request.safety is not None and request.safety not in {"safe", "sketchy", "unsafe"}:
        raise HTTPException(status_code=400, detail="Unsupported safety rating")

    result = await db.execute(
        select(Post)
        .options(selectinload(Post.tags).selectinload(Tag.category))
        .where(
            Post.id.in_(request.postIds), Post.deleted_at.is_(None), Post.owner_id == current_user.id
        )
    )
    posts = list(result.scalars().all())
    incoming_tags = [tag for tag in (normalize_tag(raw) for raw in request.tags) if tag]
    incoming_set = set(incoming_tags)
    now = datetime.utcnow()

    for post in posts:
        if tag_mode:
            existing_tags = [tag.name for tag in (post.tags or [])]
            if tag_mode == "add":
                next_tags = list(dict.fromkeys([*existing_tags, *incoming_tags]))
            elif tag_mode == "remove":
                next_tags = [tag for tag in existing_tags if normalize_tag(tag) not in incoming_set]
            elif tag_mode == "replace":
                next_tags = incoming_tags
            else:
                next_tags = []
            await replace_tags_for_post(db, post, next_tags)
        if request.safety is not None:
            post.safety = request.safety
            post.updated_at = now

    await db.commit()
    return {"updated": len(posts)}


router.include_router(posts_optimize.router)
router.include_router(posts_media.router)
