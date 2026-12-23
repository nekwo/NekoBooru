"""Sending posts' files and thumbnails: to whoever is signed in and may see them, and to the image CDN.

Included into posts.router.
"""

import asyncio
from pathlib import Path
from typing import Optional

from fastapi import APIRouter, HTTPException, Request, Response
from fastapi.responses import FileResponse
from sqlalchemy import select
from sqlalchemy.orm import Session

from ...accounts import for_signed_in_user, in_lookup_session, read_visible_libraries, visible_to
from ...media import CDN_PATH, VIDEO_EXTENSIONS, content_type, files_are_here, has_copy, original, thumbnail
from ...models import Post, User
from ..cdn_clearing import cache_tags
from ..image_cdn import open_link
from ..lookup import has_file
from ..stored_files import gif_copy

router = APIRouter()


# What an address answers never changes: a file's name is its own SHA-256, and a
# thumbnail made again gets a new address (Post.thumb_url).
_KEEP_FOR_GOOD = "private, max-age=31536000, immutable"


def _media_post(filename: str, current_user: User, db: Session, *extension) -> Post:
    """A post of the file a media/thumb filename names, with only that name loaded.

    Filenames are ``{sha256}{ext}`` - content-addressed, so the URL itself
    carries no owner info. Look for a post of it among those this user can see
    and 404 (not 403) if there is none, same as any other post lookup. A deleted
    post is there only for whoever may change it, and so restore it.
    The rest of the name is still the caller's: compare the whole path with the
    post's own before opening it, or ``<sha256>\\..\\..`` climbs out on Windows.
    """
    found = select(Post.sha256, Post.extension).where(Post.sha256 == filename[:64], has_file(), *extension)
    row = db.execute(found.where(Post.deleted_at.is_(None), visible_to(Post.owner_id, current_user))).first()
    if not row:
        row = db.execute(found.where(read_visible_libraries(db, current_user).rights.posts)).first()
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
    post, user_id = await for_signed_in_user(
        request, lambda db, user: (_media_post(filename, user, db, Post.extension == filename[64:]), user.id)
    )
    if f"{subdir}/{filename}" != post.content_path:
        raise HTTPException(status_code=404, detail="File not found")
    stored = original(post.sha256, post.extension)

    ext = Path(filename).suffix.lower()

    # On-demand video -> GIF conversion (cached by sha/filename).
    if format == "gif" and ext in VIDEO_EXTENSIONS:
        try:
            gif = await gif_copy(stored, post.sha256, user_id)
        except FileNotFoundError as exc:
            raise HTTPException(status_code=404, detail="File not found") from exc
        if gif is None:
            raise HTTPException(status_code=500, detail="Failed to convert video to GIF")
        return FileResponse(gif, media_type="image/gif", filename=gif.name)

    headers = {"etag": f'"{post.sha256}"', "cache-control": _KEEP_FOR_GOOD}
    if has_copy(request.headers.get("if-none-match"), headers["etag"]):
        return Response(status_code=304, headers=headers)
    answer = await stored.answer(request, content_type(ext), headers)
    if answer is None:
        raise HTTPException(status_code=404, detail="File not found")
    return answer


@router.get("/media/thumbs/{subdir}/{filename}")
async def serve_thumbnail(
    subdir: str,
    filename: str,
    request: Request,
):
    """Serve thumbnail files."""

    def answer() -> Response | None:
        return thumbnail(filename[:64]).small_answer("image/jpeg", _KEEP_FOR_GOOD, request.headers.get("if-none-match"))

    def find(db: Session, user: User) -> Response | None:
        if f"{subdir}/{filename}" != _media_post(filename, user, db).thumb_path:
            raise HTTPException(status_code=404, detail="Thumbnail not found")
        # From the disk in the same trip; an object storage must not hold up who else signs in.
        return answer() if files_are_here() else None

    response = await for_signed_in_user(request, find)
    if response is None and not files_are_here():
        response = await asyncio.to_thread(answer)
    if response is None:
        raise HTTPException(status_code=404, detail="Thumbnail not found")
    return response


@router.get(CDN_PATH.removeprefix("/api") + "{expires}/{signature}/{kind}/{name}")
async def serve_to_cdn(expires: str, signature: str, kind: str, name: str, request: Request):
    """A file for the image CDN: the signature in the link stands for the sign-in.

    No cache may keep the answer for longer than the link lives.
    """
    link = await in_lookup_session(lambda db: open_link(db, expires, signature, kind, name))
    answer = None
    if link is not None:
        sha256 = link.file.name[:64]
        headers = {
            "etag": f'"{sha256 if kind == "posts" else name}"',
            "cache-control": f"public, max-age={link.seconds_left}",
            "cache-tag": cache_tags(sha256),
        }
        if has_copy(request.headers.get("if-none-match"), headers["etag"]):
            return Response(status_code=304, headers=headers)
        answer = await link.file.answer(request, content_type(link.file.extension), headers)
    if answer is None:
        raise HTTPException(status_code=404, detail="File not found")
    return answer
