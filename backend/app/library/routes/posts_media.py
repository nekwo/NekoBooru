"""Authenticated media and thumbnail serving for posts.

Included into posts.router.
"""

from pathlib import Path
from typing import Optional

from fastapi import APIRouter, HTTPException, Request, Response
from fastapi.responses import FileResponse
from sqlalchemy import select
from sqlalchemy.orm import Session

from ...core import settings
from ...accounts import for_signed_in_user, visible_to
from ...media import has_copy, small_file_response
from ...models import Post, User
from ..file_types import VIDEO_EXTENSIONS, content_type
from ..stored_files import gif_copy

router = APIRouter()


# A file's name is its own SHA-256, so what an address answers never changes.
_ORIGINAL_CACHE = "private, max-age=31536000, immutable"
# Its thumbnail can be made again (upright_sizes.py), so that one is checked again now and then:
# a day without asking, then shown from the cache while the browser asks.
_THUMBNAIL_CACHE = "private, max-age=86400, stale-while-revalidate=2592000"


def _media_post(filename: str, current_user: User, db: Session) -> Post:
    """The post a media/thumb filename belongs to, with only its file's name loaded.

    Filenames are ``{sha256}{ext}`` - content-addressed, so the URL itself
    carries no owner info. Look the post up by its hash prefix and 404 (not
    403) if it's outside what this user can see, same as any other post lookup.
    The rest of the name is still the caller's: compare the whole path with the
    post's own before opening it, or ``<sha256>\\..\\..`` climbs out on Windows.
    """
    row = db.execute(
        select(Post.sha256, Post.extension).where(
            Post.sha256 == filename[:64], visible_to(Post.owner_id, current_user)
        )
    ).first()
    if not row:
        raise HTTPException(status_code=404, detail="File not found")
    return Post(sha256=row.sha256, extension=row.extension)


# Media serving routes
@router.get("/media/posts/{subdir}/{filename}")
async def serve_post_media(
    subdir: str,
    filename: str,
    request: Request,
    format: Optional[str] = None,
):
    """Serve original post media files.

    Pass ``?format=gif`` on a video (mp4/webm) to download an animated GIF
    transcoded from the video. The conversion is cached so repeat requests are
    cheap. The stored file is never modified.
    """
    post = await for_signed_in_user(request, lambda db, user: _media_post(filename, user, db))
    file_path = settings.posts_dir / post.content_path
    if f"{subdir}/{filename}" != post.content_path or not file_path.exists():
        raise HTTPException(status_code=404, detail="File not found")

    ext = Path(filename).suffix.lower()

    # On-demand video -> GIF conversion (cached by sha/filename).
    if format == "gif" and ext in VIDEO_EXTENSIONS:
        gif = await gif_copy(file_path, post.sha256)
        if gif is None:
            raise HTTPException(status_code=500, detail="Failed to convert video to GIF")
        return FileResponse(gif, media_type="image/gif", filename=gif.name)

    headers = {"etag": f'"{post.sha256}"', "cache-control": _ORIGINAL_CACHE}
    if has_copy(request.headers.get("if-none-match"), headers["etag"]):
        return Response(status_code=304, headers=headers)
    return FileResponse(file_path, media_type=content_type(ext), headers=headers)


@router.get("/media/thumbs/{subdir}/{filename}")
async def serve_thumbnail(
    subdir: str,
    filename: str,
    request: Request,
):
    """Serve thumbnail files."""

    def find(db: Session, user: User) -> Response:
        post = _media_post(filename, user, db)
        response = None
        if f"{subdir}/{filename}" == post.thumb_path:
            response = small_file_response(
                settings.thumbs_dir / post.thumb_path,
                "image/jpeg",
                _THUMBNAIL_CACHE,
                request.headers.get("if-none-match"),
            )
        if response is None:
            raise HTTPException(status_code=404, detail="Thumbnail not found")
        return response

    return await for_signed_in_user(request, find)
