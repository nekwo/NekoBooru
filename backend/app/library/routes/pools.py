from typing import Literal, Optional
from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import JSONResponse
from pydantic import BaseModel
from sqlalchemy import select, func
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from ...core import among, get_db
from ...accounts import Libraries, get_current_user, library_to_manage, rights_of, visible_libraries
from ...models import Pool, PoolPost, Post, User
from ..lookup import post_page_dicts

router = APIRouter(prefix="/api/pools", tags=["pools"])


class CreatePoolRequest(BaseModel):
    name: str
    description: Optional[str] = None
    library: Optional[Literal["mine", "server"]] = None  # "server" for admins


class UpdatePoolRequest(BaseModel):
    name: Optional[str] = None
    description: Optional[str] = None


class AddPostsRequest(BaseModel):
    postIds: list[int]


class ReorderRequest(BaseModel):
    postIds: list[int]  # New order of post IDs


async def _changeable_pool(db: AsyncSession, user: User, pool_id: int) -> Pool:
    """The pool with its entries, if this user may change it: a shared library's pools are read-only."""
    libraries = (await rights_of(db, user)).libraries
    result = await db.execute(
        select(Pool).options(selectinload(Pool.posts)).where(Pool.id == pool_id, Pool.owner_id.in_(libraries))
    )
    pool = result.scalars().first()
    if not pool:
        raise HTTPException(status_code=404, detail="Pool not found")
    return pool


def _pool_dict(pool: Pool, post_count: int, libraries: Libraries) -> dict:
    return pool.to_dict(
        post_count,
        shared_by=libraries.get(pool.owner_id),
        can_edit=pool.owner_id in libraries.rights.libraries,
        in_server_library=libraries.is_server_library(pool.owner_id),
    )


async def _post_counts(db: AsyncSession, pool_ids: list[int]) -> dict[int, int]:
    """How many posts each pool shows: a deleted post keeps its place, but is not counted until restored."""
    # Few posts are deleted, so this is much less to read than every pooled post.
    deleted = select(Post.id).where(Post.deleted_at.is_not(None))
    counts = await db.execute(
        select(PoolPost.pool_id, func.count(PoolPost.id))
        .where(PoolPost.pool_id.in_(pool_ids), PoolPost.post_id.not_in(deleted))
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
    libraries = await visible_libraries(db, current_user)
    conditions = [Pool.owner_id.in_(libraries)]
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
        "results": [_pool_dict(pool, counts.get(pool.id, 0), libraries) for pool in pools],
        "total": total,
        "page": page,
        "limit": limit,
    }


@router.get("/{pool_id}")
async def get_pool(
    pool_id: int, current_user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)
):
    """Get a single pool with its posts."""
    libraries = await visible_libraries(db, current_user)
    result = await db.execute(select(Pool).where(Pool.id == pool_id, Pool.owner_id.in_(libraries)))
    pool = result.scalars().first()

    if not pool:
        raise HTTPException(status_code=404, detail="Pool not found")

    pooled = await db.execute(
        select(Post)
        .join(PoolPost, PoolPost.post_id == Post.id)
        .where(PoolPost.pool_id == pool_id, Post.deleted_at.is_(None))
        .order_by(PoolPost.order, PoolPost.id)
    )
    posts = await post_page_dicts(db, pooled.scalars().all(), current_user.id, libraries)
    return JSONResponse({**_pool_dict(pool, len(posts), libraries), "posts": posts})


@router.post("")
async def create_pool(
    request: CreatePoolRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Create a new pool."""
    owner_id = await library_to_manage(db, current_user, request.library)
    pool = Pool(owner_id=owner_id, name=request.name, description=request.description)
    db.add(pool)
    await db.commit()
    return _pool_dict(pool, 0, await visible_libraries(db, current_user))


@router.put("/{pool_id}")
async def update_pool(
    pool_id: int,
    request: UpdatePoolRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Update a pool."""
    pool = await _changeable_pool(db, current_user, pool_id)

    if request.name is not None:
        pool.name = request.name
    if request.description is not None:
        pool.description = request.description

    await db.commit()
    count = (await _post_counts(db, [pool.id])).get(pool.id, 0)
    return _pool_dict(pool, count, await visible_libraries(db, current_user))


@router.delete("/{pool_id}")
async def delete_pool(
    pool_id: int, current_user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)
):
    """Delete a pool."""
    pool = await _changeable_pool(db, current_user, pool_id)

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
    pool = await _changeable_pool(db, current_user, pool_id)

    # Get current max order
    max_order = max((pp.order for pp in pool.posts), default=-1)

    # Add new posts (only ones of the pool's own library - a pool can't curate
    # someone else's private content, shared-visible or not).
    result = await db.execute(select(Post.id).where(Post.id.in_(among(request.postIds)), Post.owner_id == pool.owner_id))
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
    libraries = (await rights_of(db, current_user)).libraries
    result = await db.execute(
        select(PoolPost)
        .join(Pool, Pool.id == PoolPost.pool_id)
        .where(PoolPost.pool_id == pool_id, PoolPost.post_id == post_id, Pool.owner_id.in_(libraries))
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
    pool = await _changeable_pool(db, current_user, pool_id)

    # Create mapping of post_id to PoolPost
    pool_posts = {pp.post_id: pp for pp in pool.posts}

    # Update order based on request
    for i, post_id in enumerate(request.postIds):
        if post_id in pool_posts:
            pool_posts[post_id].order = i

    await db.commit()
    return {"success": True}
