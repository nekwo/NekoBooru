"""Post AI endpoints: saved AI analyses and per-post auto-tag preview/apply.

Included into posts.router.
"""

from typing import Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession

from ...core import async_session, get_db
from ...accounts import USE_AI, check_may, get_current_user, require_ai
from ...ai import (
    apply_post,
    delete_post_analysis,
    list_post_analysis,
    options_for_request,
    preview_post,
    save_analysis_from_result,
    set_manual_description,
    update_post_analysis_description,
)
from ...models import User
from .access import require_changeable_post, require_visible_post, visible_post_dict

router = APIRouter()


class SaveAiAnalysisRequest(BaseModel):
    suggestion: dict = {}
    settings: dict = {}
    profile: Optional[str] = None


class UpdateAiAnalysisRequest(BaseModel):
    description: str = ""


class ManualAiAnalysisRequest(BaseModel):
    description: str


@router.get("/posts/{post_id}/ai-analysis")
async def get_post_ai_analysis(
    post_id: int, current_user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)
):
    """Return saved semantic/Qwen analysis for a post."""
    await require_visible_post(db, current_user, post_id)
    return {"postId": post_id, "results": await list_post_analysis(db, post_id)}


@router.post("/posts/{post_id}/ai-analysis")
async def save_post_ai_analysis(
    post_id: int,
    request: SaveAiAnalysisRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Persist Qwen semantic evidence from an AI preview for later search."""
    await require_changeable_post(db, current_user, post_id)

    opts = options_for_request(request.settings)
    saved = await save_analysis_from_result(
        db,
        post_id,
        request.suggestion or {},
        opts=opts,
        profile=request.profile or "post",
    )
    if saved:
        await db.commit()
    return {"postId": post_id, "saved": len(saved), "results": await list_post_analysis(db, post_id)}


@router.put("/posts/{post_id}/ai-analysis/{analysis_id}")
async def update_saved_post_ai_analysis(
    post_id: int,
    analysis_id: int,
    request: UpdateAiAnalysisRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Edit the saved semantic description for a post analysis."""
    await require_changeable_post(db, current_user, post_id)

    analysis = await update_post_analysis_description(db, post_id, analysis_id, request.description)
    if not analysis:
        raise HTTPException(status_code=404, detail="AI analysis not found")
    await db.commit()
    await db.refresh(analysis)
    return analysis.to_dict()


@router.post("/posts/{post_id}/ai-analysis/manual")
async def add_manual_post_ai_analysis(
    post_id: int,
    request: ManualAiAnalysisRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Write a semantic description by hand, for a post the AI never described."""
    await require_changeable_post(db, current_user, post_id)
    analysis = await set_manual_description(db, post_id, request.description)
    if not analysis:
        raise HTTPException(status_code=422, detail="Enter a description.")
    await db.commit()
    return {"postId": post_id, "results": await list_post_analysis(db, post_id)}


@router.delete("/posts/{post_id}/ai-analysis")
async def delete_saved_post_ai_analysis(
    post_id: int, current_user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)
):
    """Remove saved semantic analysis for a post."""
    await require_changeable_post(db, current_user, post_id)
    deleted = await delete_post_analysis(db, post_id)
    await db.commit()
    return {"postId": post_id, "deleted": deleted}


async def _check_changeable_post(post_id: int, current_user: User) -> None:
    # A short-lived session of its own, not the request's Depends(get_db)
    # session: preview_post/apply_post below open their own separate
    # connection to do their actual work, and holding this request's session
    # open with an uncommitted read transaction while that second connection
    # tries to write causes "database is locked" on SQLite.
    async with async_session() as session:
        await require_changeable_post(session, current_user, post_id)


@router.post("/posts/{post_id}/auto-tags/preview")
async def preview_auto_tags(
    post_id: int,
    body: dict | None = None,
    current_user: User = Depends(require_ai),
):
    """Preview AI tag suggestions for a single post without applying."""
    await _check_changeable_post(post_id, current_user)
    body = body or {}
    try:
        return await preview_post(post_id, overrides=body.get("settings") or {})
    except ValueError:
        raise HTTPException(status_code=404, detail="Post not found")


@router.post("/posts/{post_id}/auto-tags/apply")
async def apply_auto_tags(
    post_id: int,
    body: dict | None = None,
    current_user: User = Depends(get_current_user),
):
    """Apply AI tag suggestions, or edited suggestions, to a single post.

    ``addTags`` and ``removeTags`` change only those tags and win over ``tags``, the whole list.
    """
    await _check_changeable_post(post_id, current_user)
    body = body or {}
    change = {key: body.get(key) for key in ("addTags", "removeTags")}
    for key, names in change.items():
        if names is not None and not (isinstance(names, list) and all(isinstance(name, str) for name in names)):
            raise HTTPException(status_code=422, detail=f"{key} is a list of tag names.")
    if body.get("tags") is None and change["addTags"] is None and change["removeTags"] is None:  # the models are asked
        check_may(current_user, USE_AI)
    try:
        await apply_post(
            post_id,
            current_user.id,
            tags=body.get("tags"),
            safety=body.get("safety"),
            categories=body.get("categories") or {},
            display_names=body.get("displayNames") or {},
            overrides=body.get("settings") or {},
            suggestion=body.get("suggestion") or {},
            save_analysis=body.get("saveAnalysis") is True,
            profile=body.get("profile") or "post",
            add_tags=change["addTags"],
            remove_tags=change["removeTags"],
        )
    except ValueError:
        raise HTTPException(status_code=404, detail="Post not found")
    async with async_session() as session:
        return await visible_post_dict(session, current_user, post_id)
