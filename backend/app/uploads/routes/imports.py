"""Uploads fetched from an address: a file, a page yt-dlp reads, a Pixiv animation or a Fediverse post.

Included into files.router.
"""
from contextlib import nullcontext

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel

from ...accounts import check_may, get_current_user, require_links
from ...models import User
from ..fediverse_import import import_fediverse_post
from ..job_state import network_slots
from ..pixiv_ugoira import import_pixiv_ugoira
from ..remote_files import ImportFailed, require_room, tick_for
from ..url_download import download_progress, download_url
from ..waiting import require_room_for
from ..ytdlp_download import download_with_ytdlp

router = APIRouter()


class UrlFetchRequest(BaseModel):
    url: str
    cookies: str | None = None
    referer: str | None = None
    # Caller-chosen id to poll /from-url/progress/<id> with while it downloads.
    progressId: str | None = None


class PixivUgoiraRequest(BaseModel):
    url: str
    frames: list[dict]


class FediverseRequest(BaseModel):
    url: str


async def _answer(importing, user: User, *, takes_its_turns: bool = False) -> dict:
    """What the import returns, once it is this account's turn; ``takes_its_turns``: it sees to that itself."""
    try:
        require_room()
        await require_room_for(user.id)
        async with nullcontext() if takes_its_turns else network_slots.turn_for_request(user.id):
            return await importing
    except ImportFailed as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.detail) from exc
    finally:
        importing.close()  # when it was refused before it began


@router.post("/from-url")
async def upload_from_url(request: UrlFetchRequest, current_user: User = Depends(get_current_user)):
    """
    Fetch a file from a URL and get a token for creating a post.
    Useful for pasting images from other websites.
    """
    check_may(current_user, tick_for(request.url))
    return await _answer(
        download_url(request.url, current_user.id, referer=request.referer, progress_id=request.progressId),
        current_user,
    )


@router.get("/from-url/progress/{progress_id}")
async def from_url_progress(progress_id: str, current_user: User = Depends(get_current_user)):
    """How far a followed /from-url download has got: bytes received and total."""
    progress = download_progress(progress_id)
    if progress is None:
        raise HTTPException(status_code=404, detail="Unknown download")
    return progress


@router.post("/from-ytdlp")
async def upload_from_ytdlp(request: UrlFetchRequest, current_user: User = Depends(get_current_user)):
    """
    Download a video using yt-dlp and get a token for creating a post.
    Supports Twitter/X, YouTube, TikTok, Instagram, Reddit, and 1000+ other sites.
    """
    check_may(current_user, tick_for(request.url))
    return await _answer(download_with_ytdlp(request.url, current_user.id, cookies=request.cookies), current_user)


@router.post("/from-pixiv-ugoira")
async def upload_from_pixiv_ugoira(request: PixivUgoiraRequest, current_user: User = Depends(require_links)):
    """Download a trusted Pixiv ugoira frame ZIP and convert it to MP4."""
    importing = import_pixiv_ugoira(request.url, request.frames, current_user.id)
    return await _answer(importing, current_user, takes_its_turns=True)


@router.post("/from-fediverse")
async def upload_from_fediverse(request: FediverseRequest, current_user: User = Depends(require_links)):
    """
    Fetch media from a Pleroma or Misskey post.
    Auto-detects the platform via NodeInfo, downloads all media attachments,
    and returns a token per attachment along with suggested tags.
    """
    return await _answer(import_fediverse_post(request.url, current_user.id), current_user)
