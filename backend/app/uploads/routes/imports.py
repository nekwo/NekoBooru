"""Uploads fetched from an address: a file, a page yt-dlp reads, a Pixiv animation or a Fediverse post.

Included into files.router.
"""
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import AbstractAsyncContextManager, asynccontextmanager

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import JSONResponse
from pydantic import BaseModel

from ...accounts import DOWNLOAD_LINKS, check_may, get_current_user, may_still, require_links
from ...core import FairSlots
from ...models import User
from ..fediverse_import import import_fediverse_post
from ..job_state import network_slots
from ..later import now_or_later, outcome_of, refuse_too_many_imports
from ..pixiv_ugoira import import_pixiv_ugoira
from ..remote_files import ImportFailed, require_room, tick_for
from ..url_download import download_progress, download_url
from ..waiting import require_room_for
from ..ytdlp_download import download_with_ytdlp

router = APIRouter()

# Holds one of these slots for the import.
Turn = Callable[[FairSlots], AbstractAsyncContextManager[None]]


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


async def answer(
    request: ImportRequest, user: User, tick: str, importing: Callable[[Turn], Awaitable[dict]],
    *, takes_its_turns: bool = False,
):
    """What the import returns, or where to ask for it.

    ``tick``: what the account must be allowed for it. ``takes_its_turns``: it sees to that itself,
    with the ``Turn`` it is given. An import that is asked for by its id later waits its turn however
    long that takes; the others are refused as ServerBusy says.
    """
    owner_id = user.id

    @asynccontextmanager
    async def turn(slots: FairSlots) -> AsyncIterator[None]:
        async with slots.turn(owner_id) if request.mayAnswerLater else slots.turn_for_request(owner_id):
            # That can have been a long time ago.
            if not await may_still(owner_id, tick):
                message = "An admin no longer allows this account to have the server fetch this link."
                raise ImportFailed(403, {"code": "not_allowed", "message": message})
            await _require_room(owner_id)
            yield

    async def run() -> dict:
        try:
            await _require_room(owner_id)
            if takes_its_turns:
                return await importing(turn)
            async with turn(network_slots):
                return await importing(turn)
        except ImportFailed as exc:
            raise HTTPException(status_code=exc.status_code, detail=exc.detail) from exc

    if not request.mayAnswerLater:
        return await run()
    refuse_too_many_imports(owner_id)
    import_id, result = await now_or_later(owner_id, run())
    return result if import_id is None else JSONResponse({"import": {"id": import_id}}, status_code=202)


async def _require_room(owner_id: int) -> None:
    require_room()
    await require_room_for(owner_id)


@router.post("/from-url")
async def upload_from_url(request: UrlFetchRequest, current_user: User = Depends(get_current_user)):
    """
    Fetch a file from a URL and get a token for creating a post.
    Useful for pasting images from other websites.
    """
    tick, owner_id = tick_for(request.url), current_user.id
    check_may(current_user, tick)
    return await answer(request, current_user, tick, lambda _: download_url(
        request.url, owner_id, referer=request.referer, progress_id=request.progressId
    ))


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
    tick, owner_id = tick_for(request.url), current_user.id
    check_may(current_user, tick)
    return await answer(
        request, current_user, tick, lambda _: download_with_ytdlp(request.url, owner_id, cookies=request.cookies)
    )


@router.post("/from-pixiv-ugoira")
async def upload_from_pixiv_ugoira(request: PixivUgoiraRequest, current_user: User = Depends(require_links)):
    """Download a trusted Pixiv ugoira frame ZIP and convert it to MP4."""
    owner_id = current_user.id
    return await answer(
        request, current_user, DOWNLOAD_LINKS,
        lambda turn: import_pixiv_ugoira(request.url, request.frames, owner_id, turn), takes_its_turns=True,
    )


@router.post("/from-fediverse")
async def upload_from_fediverse(request: FediverseRequest, current_user: User = Depends(require_links)):
    """
    Fetch media from a Pleroma or Misskey post.
    Auto-detects the platform via NodeInfo, downloads all media attachments,
    and returns a token per attachment along with suggested tags.
    """
    owner_id = current_user.id
    return await answer(request, current_user, DOWNLOAD_LINKS, lambda _: import_fediverse_post(request.url, owner_id))
