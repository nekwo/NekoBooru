"""Favorites and authenticated media/thumbnail serving for posts.

Included into posts.router.
"""

import asyncio
import uuid
from pathlib import Path
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import FileResponse
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from ...core import get_db, settings
from ...accounts import get_current_user, visible_owner_ids
from ...models import Favorite, Post, User
from ...media import convert_video_to_gif

router = APIRouter()

# One conversion at a time: FFmpeg uses every core, and two requests for the
# same post would otherwise both make its GIF.
_gif_lock = asyncio.Lock()


async def _make_gif(video: Path, gif: Path) -> bool:
    """Convert ``video`` into ``gif``, which appears only once it is complete."""
    async with _gif_lock:
        if gif.exists():
            return True
        partial = gif.with_name(f"{gif.stem}.{uuid.uuid4().hex}.gif")
        if not await asyncio.to_thread(convert_video_to_gif, video, partial):
            return False
        partial.replace(gif)
        return True


@router.post("/posts/{post_id}/favorite")
async def toggle_favorite(
    post_id: int, current_user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)
):
    """Toggle favorite status on a post for the current user.

    A shared-library viewer may favorite a post they can see, independently
    of the post's owner - so this looks up *this user's* favorite row, not
    just whether the post has one at all.
    """
    owner_ids = await visible_owner_ids(db, current_user)
    result = await db.execute(
        select(Post).options(selectinload(Post.favorites)).where(Post.id == post_id, Post.owner_id.in_(owner_ids))
    )
    post = result.scalars().first()

    if not post:
        raise HTTPException(status_code=404, detail="Post not found")

    existing = next((f for f in post.favorites if f.user_id == current_user.id), None)
    if existing:
        await db.delete(existing)
        is_favorited = False
    else:
        fav = Favorite(post_id=post_id, user_id=current_user.id)
        db.add(fav)
        is_favorited = True

    await db.commit()
    return {"isFavorited": is_favorited}


async def _media_post(filename: str, current_user: User, db: AsyncSession) -> Post:
    """The post a media/thumb filename belongs to.

    Filenames are ``{sha256}{ext}`` - content-addressed, so the URL itself
    carries no owner info. Look the post up by its hash prefix and 404 (not
    403) if it's outside what this user can see, same as any other post lookup.
    The rest of the name is still the caller's: compare the whole path with the
    post's own before opening it, or ``<sha256>\\..\\..`` climbs out on Windows.
    """
    owner_ids = await visible_owner_ids(db, current_user)
    result = await db.execute(select(Post).where(Post.sha256 == filename[:64], Post.owner_id.in_(owner_ids)))
    post = result.scalars().first()
    if not post:
        raise HTTPException(status_code=404, detail="File not found")
    return post


# Media serving routes
@router.get("/media/posts/{subdir}/{filename}")
async def serve_post_media(
    subdir: str,
    filename: str,
    format: Optional[str] = None,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Serve original post media files.

    Pass ``?format=gif`` on a video (mp4/webm) to download an animated GIF
    transcoded from the video. The conversion is cached so repeat requests are
    cheap. The stored file is never modified.
    """
    post = await _media_post(filename, current_user, db)
    file_path = settings.posts_dir / post.content_path
    if f"{subdir}/{filename}" != post.content_path or not file_path.exists():
        raise HTTPException(status_code=404, detail="File not found")

    ext = Path(filename).suffix.lower()

    # On-demand video -> GIF conversion (cached by sha/filename).
    if format == "gif" and ext in (".mp4", ".webm"):
        gif_path = settings.cache_dir / subdir / f"{Path(filename).stem}.gif"
        if not gif_path.exists() and not await _make_gif(file_path, gif_path):
            raise HTTPException(status_code=500, detail="Failed to convert video to GIF")
        return FileResponse(
            gif_path,
            media_type="image/gif",
            filename=f"{Path(filename).stem}.gif",
        )

    # Determine media type
    media_types = {
        ".jpg": "image/jpeg",
        ".jpeg": "image/jpeg",
        ".png": "image/png",
        ".gif": "image/gif",
        ".webp": "image/webp",
        ".webm": "video/webm",
        ".mp4": "video/mp4",
    }
    media_type = media_types.get(ext, "application/octet-stream")

    return FileResponse(file_path, media_type=media_type)


@router.get("/media/thumbs/{subdir}/{filename}")
async def serve_thumbnail(
    subdir: str,
    filename: str,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Serve thumbnail files."""
    post = await _media_post(filename, current_user, db)
    file_path = settings.thumbs_dir / post.thumb_path
    if f"{subdir}/{filename}" != post.thumb_path or not file_path.exists():
        raise HTTPException(status_code=404, detail="Thumbnail not found")

    return FileResponse(file_path, media_type="image/jpeg")
