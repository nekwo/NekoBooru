from contextlib import ExitStack
from datetime import datetime
from pathlib import Path
from typing import Literal, Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import JSONResponse
from pydantic import BaseModel, model_validator
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from ...core import DiskFull, get_db, unexpected
from ...accounts import (
    LIBRARY_PATTERN,
    Refusal,
    get_current_user,
    require_booru_imports,
    rights_of,
    visible_libraries,
    visible_owner_ids,
)
from ...ai import load_options
from ...boorus import find_exact_online_matches
from ...models import HIDE_PATTERN, SAFETY_LEVELS, Post, User
from ...media import MediaRefused, original, upload_name
from ...tags import change_tags_of_post, replace_tags_for_post
from ..blocked_files import refuse_blocked_file
from ..editing import TAG_MODES, delete_posts, edit_posts, restore
from ..from_upload import job_saving, upload_for_post
from ..lookup import has_file, post_by_id, post_dict, post_page_dicts
from ..moving import move_to_server_library
from ..posts import DuplicatePost, NewPost, create_post, destination_of
from ..search import get_post_neighbors, search_posts
from ..similarity import backfill_status, count_missing, duplicate_groups, find_similar, start_backfill
from . import favorites, posts_ai, posts_media, posts_optimize, posts_tagging
from .access import visible_post, visible_post_dict

router = APIRouter(prefix="/api", tags=["posts"])

# Lists of posts are returned as a JSONResponse: they are plain values already, and
# FastAPI's own conversion walks all of them (thousands of tags a page) to find that out.


class CreatePostRequest(BaseModel):
    contentToken: str
    library: Optional[Literal["mine", "server"]] = None
    safety: str = "safe"
    tags: list[str] = []
    source: Optional[str] = None
    autoTag: Optional[bool] = None
    autoTagProfile: Optional[str] = None
    tagAfterwards: bool = False
    # The client can wait for a job: a large file is answered 202 with {"job": ...}, to be asked for
    # at /api/upload-jobs/<id>. Its resultPostId is the post, and its error what would be refused here.
    mayAnswerLater: bool = False
    # Tag metadata the client already knows, e.g. the browser extension
    # importing a booru post's own artist/character/copyright split. Keyed by
    # tag name; anything absent falls back to "general" as before.
    tagCategories: dict[str, str] = {}
    tagDisplayNames: dict[str, str] = {}


class UpdatePostRequest(BaseModel):
    safety: Optional[str] = None
    # All of its tags, or only what changes: then a tag that somebody else put on it meanwhile stays.
    tags: Optional[list[str]] = None
    addTags: Optional[list[str]] = None
    removeTags: Optional[list[str]] = None
    source: Optional[str] = None
    # As on create: the category/spelling a client already knows, e.g. a tag
    # picked from a remote booru suggestion that this library has never seen.
    tagCategories: dict[str, str] = {}
    tagDisplayNames: dict[str, str] = {}

    @property
    def changes_tags(self) -> bool:
        return self.addTags is not None or self.removeTags is not None

    @model_validator(mode="after")
    def _one_way(self):
        if self.tags is not None and self.changes_tags:
            raise ValueError("Send either tags or addTags and removeTags.")
        return self


class BulkDeleteRequest(BaseModel):
    postIds: list[int]


class ToServerLibraryRequest(BaseModel):
    postIds: list[int]


class BulkUpdateRequest(BaseModel):
    postIds: list[int]
    tagMode: Optional[str] = None
    tags: list[str] = []
    safety: Optional[str] = None


def _require_safety(safety: str | None) -> None:
    if safety is not None and safety not in SAFETY_LEVELS:
        raise HTTPException(status_code=400, detail="Unsupported safety rating")


async def _duplicate_post_answer(db: AsyncSession, exc: DuplicatePost, user: User) -> HTTPException:
    post = exc.post
    detail = {
        "code": "duplicate_post",
        "message": str(exc),
        "post": await post_dict(db, user, post) if post else None,
        "postId": post.id if post else None,
        "postUrl": f"/post/{post.id}" if post else None,
        "sha256": exc.sha256,
    }
    if post:
        detail["deleted"] = post.deleted_at is not None
    return HTTPException(status_code=409, detail=detail)


def _new_post(request: CreatePostRequest, path: Path, user_id: int) -> NewPost:
    return NewPost(
        added_by_id=user_id,
        library=request.library,
        source_file=path,
        original_name=upload_name(request.contentToken),
        safety=request.safety,
        source=request.source,
        tags=request.tags,
        tag_categories=request.tagCategories,
        tag_display_names=request.tagDisplayNames,
        auto_tag=request.autoTag,
        auto_tag_profile=request.autoTagProfile,
        tag_afterwards=request.tagAfterwards,
    )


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
    # Before the file is taken: after a refusal it can still be sent to another library.
    await destination_of(db, current_user.id, request.library)
    try:
        with ExitStack() as held:
            path = held.enter_context(upload_for_post(request.contentToken, current_user.id))
            if path is None:
                raise HTTPException(status_code=404, detail="Invalid or expired content token")
            new = _new_post(request, path, current_user.id)
            if request.mayAnswerLater and (job := await job_saving(request.contentToken, new, held)):
                return JSONResponse({"job": job}, status_code=202)
            created = await create_post(db, new)
        response = await post_dict(db, current_user, created.post)
    except DuplicatePost as exc:
        raise await _duplicate_post_answer(db, exc, current_user)
    except HTTPException:
        raise
    except MediaRefused as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except DiskFull as exc:
        raise HTTPException(status_code=507, detail=str(exc)) from exc
    except Refusal:
        raise
    except Exception as exc:
        raise HTTPException(status_code=500, detail=unexpected("Saving the post", exc)) from exc
    if created.auto_tag_warning:
        response["autoTagWarning"] = created.auto_tag_warning
    if created.tagging:
        response["tagging"] = created.tagging
    return response


@router.get("/posts")
async def list_posts(
    q: str = Query("", description="Search query"),
    hide: str = Query("", pattern=HIDE_PATTERN, description="Safety levels to leave out whatever q says, e.g. sketchy,unsafe"),
    page: int = Query(1, ge=1),
    limit: int = Query(42, ge=1, le=500),
    sort: str = Query("date"),
    order: str = Query("desc"),
    library: str = Query("", pattern=LIBRARY_PATTERN, description="Whose posts: mine, user:<name>, or all you may see"),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """List posts with search and pagination."""
    libraries = await visible_libraries(db, current_user, library)
    posts, total = await search_posts(
        db, q, page, limit, sort, order,
        semantic_search=load_options().semanticSearchEnabled,
        owner_ids=list(libraries),
        current_user_id=current_user.id,
        changeable=libraries.rights.posts,
        hide=hide,
    )

    return JSONResponse({
        "results": await post_page_dicts(db, posts, current_user.id, libraries),
        "total": total,
        "page": page,
        "limit": limit,
        "pages": (total + limit - 1) // limit if limit > 0 else 0,
    })


@router.get("/posts/similarity/backfill")
async def get_similarity_backfill(current_user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    """This user's perceptual-hash backfill, and how many posts they can see still need one."""
    owner_ids = await visible_owner_ids(db, current_user)
    return {"job": backfill_status(current_user.id), "missing": await count_missing(db, owner_ids)}


@router.post("/posts/similarity/backfill")
async def start_similarity_backfill(
    current_user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)
):
    """Compute perceptual hashes for the posts this user can see that miss one (older uploads)."""
    return start_backfill(current_user.id, await visible_owner_ids(db, current_user))


@router.get("/posts/duplicates")
async def list_duplicate_groups(current_user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    """Groups of posts that share an identical perceptual hash (likely dupes)."""
    groups = await duplicate_groups(db, await visible_libraries(db, current_user), current_user.id)
    return JSONResponse({"groups": groups})


@router.get("/posts/{post_id}/similar")
async def similar_posts(
    post_id: int,
    limit: int = Query(24, ge=1, le=100),
    max_distance: int = Query(12, ge=0, le=64),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Posts visually similar to this one (perceptual-hash nearest neighbours)."""
    libraries = await visible_libraries(db, current_user)
    results = await find_similar(
        db, post_id, limit=limit, max_distance=max_distance,
        libraries=libraries, current_user_id=current_user.id,
    )
    return JSONResponse({"results": results})


@router.get("/posts/{post_id}/neighbors")
async def post_neighbors(
    post_id: int,
    q: str = Query("", description="Search query (same syntax as the list)"),
    hide: str = Query("", pattern=HIDE_PATTERN, description="Safety levels to leave out whatever q says, e.g. sketchy,unsafe"),
    sort: str = Query("date"),
    order: str = Query("desc"),
    library: str = Query("", pattern=LIBRARY_PATTERN, description="Whose posts: mine, user:<name>, or all you may see"),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Prev/next post ids around this one within the given filtered/sorted view.

    Powers arrow-key and on-screen navigation between posts that obeys the
    current search, sort and library. Returns ``{"prev": id|null, "next": id|null}``.
    """
    libraries = await visible_libraries(db, current_user, library)
    return await get_post_neighbors(
        db, post_id, q, sort, order,
        semantic_search=load_options().semanticSearchEnabled,
        owner_ids=list(libraries),
        current_user_id=current_user.id,
        changeable=libraries.rights.posts,
        hide=hide,
    )


router.include_router(posts_tagging.router)  # before /posts/{post_id}


@router.get("/posts/{post_id}")
async def get_post(post_id: int, current_user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    """Get a single post by ID."""
    return await visible_post_dict(db, current_user, post_id)


@router.get("/posts/{post_id}/online-matches")
async def get_post_online_matches(
    post_id: int, current_user: User = Depends(require_booru_imports), db: AsyncSession = Depends(get_db)
):
    """Look for byte-exact copies without uploading the post anywhere."""
    post = await visible_post(db, current_user, post_id)
    may_change = (await rights_of(db, current_user)).may_change(post)
    try:
        async with original(post.sha256, post.extension).local_async() as file_path:
            # The answer names the MD5, and that of the original is not for everybody who sees the post.
            return await find_exact_online_matches(file_path, original_md5=post.original_md5 if may_change else None)
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail="Post file not found") from exc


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
    _require_safety(request.safety)
    # From here on nobody else can write: the tags that are changed are those it has now.
    await db.execute(update(Post.__table__).where(Post.id < 0).values(sha256=""))
    # Without its tags: once loaded here, the answer would keep the old ones.
    rights = await rights_of(db, current_user)
    result = await db.execute(select(Post).where(Post.id == post_id, has_file(), rights.posts))
    post = result.scalars().first()

    if not post:
        raise HTTPException(status_code=404, detail="Post not found")

    if request.safety is not None:
        post.safety = request.safety

    if request.source is not None:
        post.source = request.source

    known = {"categories": request.tagCategories or None, "display_names": request.tagDisplayNames or None}
    if request.tags is not None:
        await replace_tags_for_post(db, post, request.tags, rights=rights, **known)
    elif request.changes_tags:
        await change_tags_of_post(db, post, request.addTags or [], request.removeTags or [], rights=rights, **known)

    # Touch updated_at so the change is recorded even when only tags changed
    # (tag associations are written via Core inserts that don't fire ORM events).
    post.updated_at = datetime.utcnow()

    await db.commit()

    return await visible_post_dict(db, current_user, post_id)


@router.post("/posts/{post_id}/restore")
async def restore_post(
    post_id: int, current_user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)
):
    """Restore a soft-deleted post so duplicate uploads can recover it."""
    post = await post_by_id(db, post_id, (await rights_of(db, current_user)).restorable)
    if not post:
        raise HTTPException(status_code=404, detail="Post not found")
    await refuse_blocked_file(db, post.sha256, post.original_sha256)

    await restore(db, post)
    await db.commit()
    return await post_dict(db, current_user, post)


@router.delete("/posts/{post_id}")
async def delete_post(
    post_id: int, current_user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)
):
    """Soft-delete a post: hidden everywhere, but it can be restored."""
    if not await delete_posts(db, current_user, [post_id]):
        raise HTTPException(status_code=404, detail="Post not found")
    return {"success": True}


@router.post("/posts/bulk-delete")
async def bulk_delete_posts(
    request: BulkDeleteRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Soft-delete many posts in one transaction (multi-select editing)."""
    return {"deleted": await delete_posts(db, current_user, request.postIds)}


@router.post("/posts/to-server-library")
async def move_posts_to_server_library(
    request: ToServerLibraryRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Move your own posts to where everybody on this server sees them."""
    return await move_to_server_library(db, current_user, request.postIds)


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
    if not request.postIds:
        return {"updated": 0}

    tag_mode = (request.tagMode or "").strip().lower()
    if tag_mode and tag_mode not in TAG_MODES:
        raise HTTPException(status_code=400, detail="Unsupported tag mode")
    _require_safety(request.safety)

    updated = await edit_posts(
        db, current_user, request.postIds, tag_mode=tag_mode, tags=request.tags, safety=request.safety
    )
    return {"updated": updated}


router.include_router(posts_optimize.router)
router.include_router(favorites.router)
router.include_router(posts_media.router)
