"""Bulk media optimisation for posts: run it, follow a job, look at a preview.

Included into posts.router.
"""

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import FileResponse
from sqlalchemy.ext.asyncio import AsyncSession

from ...core import get_db
from ...accounts import get_current_user
from ...models import User
from ..optimize import OptimizeRequest, get_job, optimize_posts, start_job
from ..optimize_previews import owned_preview

router = APIRouter()


@router.post("/posts/bulk-optimize")
async def bulk_optimize_posts(
    request: OptimizeRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    return await optimize_posts(request, db, owner_id=current_user.id)


@router.post("/posts/optimize-jobs")
async def start_optimize_job(request: OptimizeRequest, current_user: User = Depends(get_current_user)):
    return start_job(request, current_user.id)


@router.get("/posts/optimize-jobs/{job_id}")
async def get_optimize_job(job_id: str, current_user: User = Depends(get_current_user)):
    job = get_job(job_id, current_user.id)
    if job is None:
        raise HTTPException(status_code=404, detail="Optimize job not found")
    return job


@router.get("/posts/optimize-previews/{preview_id}")
async def serve_optimize_preview(preview_id: str, current_user: User = Depends(get_current_user)):
    """Serve a short-lived optimized media preview without changing the post.

    Only to the post's owner, the one user who can optimize it; 404 (not 403)
    for anyone else, as the stored media does.
    """
    preview = owned_preview(preview_id, current_user.id)
    if preview is None:
        raise HTTPException(status_code=404, detail="Optimize preview not found or expired")
    file_path, extension = preview

    media_types = {
        ".jpg": "image/jpeg",
        ".jpeg": "image/jpeg",
        ".png": "image/png",
        ".gif": "image/gif",
        ".webp": "image/webp",
        ".webm": "video/webm",
        ".mp4": "video/mp4",
    }
    return FileResponse(file_path, media_type=media_types.get(extension, "application/octet-stream"))
