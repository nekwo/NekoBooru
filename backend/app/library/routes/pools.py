from typing import Optional
from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel
from sqlalchemy import select, func
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from ...core import get_db
from ...accounts import get_current_user, visible_owner_ids
from ...models import Pool, PoolPost, Post, Tag, User

router = APIRouter(prefix="/api/pools", tags=["pools"])


class CreatePoolRequest(BaseModel):
    name: str
    description: Optional[str] = None


class UpdatePoolRequest(BaseModel):
    name: Optional[str] = None
    description: Optional[str] = None


class AddPostsRequest(BaseModel):
    postIds: list[int]


class ReorderRequest(BaseModel):
    postIds: list[int]  # New order of post IDs


async def _own_pool(db: AsyncSession, user: User, pool_id: int) -> Pool:
    """This user's own pool with its entries: a shared library's pools are read-only."""
    result = await db.execute(
        select(Pool).options(selectinload(Pool.posts)).where(Pool.id == pool_id, Pool.owner_id == user.id)
    )
    pool = result.scalars().first()
    if not pool:
        raise HTTPException(status_code=404, detail="Pool not found")
    return pool


async def _post_counts(db: AsyncSession, pool_ids: list[int]) -> dict[int, int]:
    """How many posts each pool shows: a deleted post keeps its place, but is not counted until restored."""
    counts = await db.execute(
        select(PoolPost.pool_id, func.count(PoolPost.id))
        .join(Post, Post.id == PoolPost.post_id)
        .where(PoolPost.pool_id.in_(pool_ids), Post.deleted_at.is_(None))
        .group_by(PoolPost.pool_id)
    )
    return dict(counts.tuples().all())


@router.get("")
async def list_pools(
    q: str = Query("", description="Search query"),
    page: int = Query(1, ge=1),
    limit: int = Query(20, ge=1, le=100),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """List pools with search and pagination."""
    conditions = [Pool.owner_id.in_(await visible_owner_ids(db, current_user))]
    if q:
        conditions.append(Pool.name.ilike(f"%{q}%"))

    total = (await db.execute(select(func.count(Pool.id)).where(*conditions))).scalar() or 0
    result = await db.execute(
        select(Pool)
        .where(*conditions)
        .order_by(Pool.updated_at.desc())
        .offset((page - 1) * limit)
        .limit(limit)
    )
    pools = list(result.scalars().all())
    counts = await _post_counts(db, [pool.id for pool in pools])

    return {
        "results": [pool.to_dict(counts.get(pool.id, 0)) for pool in pools],
        "total": total,
        "page": page,
        "limit": limit,
    }


@router.get("/{pool_id}")
async def get_pool(
    pool_id: int, current_user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)
):
    """Get a single pool with its posts."""
    owner_ids = await visible_owner_ids(db, current_user)
    result = await db.execute(
        select(Pool)
        .options(
            # Eager-load both children of each pooled post: to_dict() reads
            # post.tags AND post.favorites, and a lazy load of either explodes
            # with MissingGreenlet under the async engine.
            selectinload(Pool.posts).selectinload(PoolPost.post).selectinload(Post.tags).selectinload(Tag.category),
            selectinload(Pool.posts).selectinload(PoolPost.post).selectinload(Post.favorites),
        )
        .where(Pool.id == pool_id, Pool.owner_id.in_(owner_ids))
    )
    pool = result.scalars().first()

    if not pool:
        raise HTTPException(status_code=404, detail="Pool not found")

    posts = [
        pp.post.to_dict(current_user.id)
        for pp in sorted(pool.posts, key=lambda x: x.order)
        if pp.post and pp.post.deleted_at is None
    ]
    return {**pool.to_dict(len(posts)), "posts": posts}


@router.post("")
async def create_pool(
    request: CreatePoolRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Create a new pool."""
    pool = Pool(owner_id=current_user.id, name=request.name, description=request.description)
    db.add(pool)
    await db.commit()
    return pool.to_dict(0)


@router.put("/{pool_id}")
async def update_pool(
    pool_id: int,
    request: UpdatePoolRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Update a pool."""
    pool = await _own_pool(db, current_user, pool_id)

    if request.name is not None:
        pool.name = request.name
    if request.description is not None:
        pool.description = request.description

    await db.commit()
    return pool.to_dict((await _post_counts(db, [pool.id])).get(pool.id, 0))


@router.delete("/{pool_id}")
async def delete_pool(
    pool_id: int, current_user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)
):
    """Delete a pool."""
    pool = await _own_pool(db, current_user, pool_id)

    await db.delete(pool)
    await db.commit()
    return {"success": True}


@router.post("/{pool_id}/posts")
async def add_posts_to_pool(
    pool_id: int,
    request: AddPostsRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Add posts to a pool."""
    pool = await _own_pool(db, current_user, pool_id)

    # Get current max order
    max_order = max((pp.order for pp in pool.posts), default=-1)

    # Add new posts (only ones this user actually owns - a pool can't curate
    # someone else's private content, shared-visible or not).
    result = await db.execute(select(Post.id).where(Post.id.in_(request.postIds), Post.owner_id == current_user.id))
    addable = set(result.scalars()) - {pp.post_id for pp in pool.posts}
    for post_id in dict.fromkeys(request.postIds):
        if post_id in addable:
            max_order += 1
            db.add(PoolPost(pool_id=pool_id, post_id=post_id, order=max_order))

    await db.commit()
    return {"success": True}


@router.delete("/{pool_id}/posts/{post_id}")
async def remove_post_from_pool(
    pool_id: int,
    post_id: int,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Remove a post from a pool."""
    result = await db.execute(
        select(PoolPost)
        .join(Pool, Pool.id == PoolPost.pool_id)
        .where(PoolPost.pool_id == pool_id, PoolPost.post_id == post_id, Pool.owner_id == current_user.id)
    )
    pool_post = result.scalars().first()

    if not pool_post:
        raise HTTPException(status_code=404, detail="Post not in pool")

    await db.delete(pool_post)
    await db.commit()
    return {"success": True}


@router.put("/{pool_id}/reorder")
async def reorder_pool(
    pool_id: int,
    request: ReorderRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Reorder posts in a pool."""
    pool = await _own_pool(db, current_user, pool_id)

    # Create mapping of post_id to PoolPost
    pool_posts = {pp.post_id: pp for pp in pool.posts}

    # Update order based on request
    for i, post_id in enumerate(request.postIds):
        if post_id in pool_posts:
            pool_posts[post_id].order = i

    await db.commit()
    return {"success": True}
