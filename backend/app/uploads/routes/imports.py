"""Uploads fetched from an address: a file, a page yt-dlp reads, a Pixiv animation or a Fediverse post.

Included into files.router.
"""
from contextlib import nullcontext

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import JSONResponse
from pydantic import BaseModel

from ...accounts import check_may, get_current_user, require_links
from ...models import User
from ..fediverse_import import import_fediverse_post
from ..job_state import network_slots
from ..later import now_or_later, outcome_of
from ..pixiv_ugoira import import_pixiv_ugoira
from ..remote_files import ImportFailed, require_room, tick_for
from ..url_download import download_progress, download_url
from ..waiting import require_room_for
from ..ytdlp_download import download_with_ytdlp

router = APIRouter()


class ImportRequest(BaseModel):
    # The caller can ask again: one that takes long is answered with 202 and {"import": {"id"}},
    # and /uploads/imports/<id> then says how it went.
    mayAnswerLater: bool = False


class UrlFetchRequest(ImportRequest):
    url: str
    cookies: str | None = None
    referer: str | None = None
    # Caller-chosen id to poll /from-url/progress/<id> with while it downloads.
    progressId: str | None = None


class PixivUgoiraRequest(ImportRequest):
    url: str
    frames: list[dict]


class FediverseRequest(ImportRequest):
    url: str


async def answer(request: ImportRequest, importing, user: User, *, takes_its_turns: bool = False):
    """What the import returns, or where to ask for it; ``takes_its_turns``: it sees to that itself."""
    running = _in_turn(importing, user.id, takes_its_turns)
    if not request.mayAnswerLater:
        return await running
    import_id, result = await now_or_later(user.id, running)
    return result if import_id is None else JSONResponse({"import": {"id": import_id}}, status_code=202)


async def _in_turn(importing, owner_id: int, takes_its_turns: bool) -> dict:
    try:
        require_room()
        await require_room_for(owner_id)
        async with nullcontext() if takes_its_turns else network_slots.turn_for_request(owner_id):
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
    return await answer(
        request,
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


@router.get("/imports/{import_id}")
async def import_outcome(import_id: str, current_user: User = Depends(get_current_user)):
    """How an import went that was answered with its id."""
    outcome = outcome_of(import_id, current_user.id)
    if outcome is None:
        raise HTTPException(status_code=404, detail="The server no longer knows this download. Start it again.")
    return outcome


@router.post("/from-ytdlp")
async def upload_from_ytdlp(request: UrlFetchRequest, current_user: User = Depends(get_current_user)):
    """
    Download a video using yt-dlp and get a token for creating a post.
    Supports Twitter/X, YouTube, TikTok, Instagram, Reddit, and 1000+ other sites.
    """
    check_may(current_user, tick_for(request.url))
    return await answer(
        request, download_with_ytdlp(request.url, current_user.id, cookies=request.cookies), current_user
    )


@router.post("/from-pixiv-ugoira")
async def upload_from_pixiv_ugoira(request: PixivUgoiraRequest, current_user: User = Depends(require_links)):
    """Download a trusted Pixiv ugoira frame ZIP and convert it to MP4."""
    importing = import_pixiv_ugoira(request.url, request.frames, current_user.id)
    return await answer(request, importing, current_user, takes_its_turns=True)


@router.post("/from-fediverse")
async def upload_from_fediverse(request: FediverseRequest, current_user: User = Depends(require_links)):
    """
    Fetch media from a Pleroma or Misskey post.
    Auto-detects the platform via NodeInfo, downloads all media attachments,
    and returns a token per attachment along with suggested tags.
    """
    return await answer(request, import_fediverse_post(request.url, current_user.id), current_user)
