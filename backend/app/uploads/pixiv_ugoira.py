"""A Pixiv animation (ugoira): its frame ZIP downloaded and saved as an MP4."""
from __future__ import annotations

import asyncio
import uuid
import zipfile
from collections.abc import Callable
from contextlib import AbstractAsyncContextManager

import httpx

from ..core import FairSlots, public_client, settings
from ..media import (
    check_ffmpeg_available,
    convert_ugoira_zip_to_mp4,
    normalize_frames,
    transcode_slots,
    validate_pixiv_ugoira_url,
)
from .job_state import network_slots
from .media_sites import BROWSER_USER_AGENT
from .remote_files import ImportFailed, save_response
from .waiting import accept


async def import_pixiv_ugoira(
    url: str, frames: list[dict], owner_id: int, turn: Callable[[FairSlots], AbstractAsyncContextManager[None]]
) -> dict:
    """Download a trusted Pixiv frame ZIP, and return an upload token of ``owner_id``'s for the MP4.

    Takes a ``turn`` for the download and, when that has ended, one for the conversion.
    """
    try:
        url = validate_pixiv_ugoira_url(url)
        frames = normalize_frames(frames)
    except ValueError as exc:
        raise ImportFailed(status_code=400, detail=str(exc)) from exc
    if not check_ffmpeg_available():
        raise ImportFailed(status_code=503, detail="FFmpeg is required to import Pixiv animations")

    token = str(uuid.uuid4())
    settings.uploads_dir.mkdir(parents=True, exist_ok=True)
    archive_path = settings.uploads_dir / f"{token}.ugoira.zip"
    output_path = settings.uploads_dir / f"{token}.mp4"
    registered = False
    try:
        timeout = httpx.Timeout(120.0, connect=20.0)
        async with turn(network_slots), public_client(timeout) as client:
            async with client.stream("GET", url, headers={
                "User-Agent": BROWSER_USER_AGENT,
                "Accept": "application/zip,application/octet-stream,*/*",
                "Referer": "https://www.pixiv.net/",
            }) as response:
                response.raise_for_status()
                validate_pixiv_ugoira_url(str(response.url))
                await save_response(
                    response, archive_path, limit=512 * 1024 * 1024, too_large="Pixiv animation archive is too large"
                )

        async with turn(transcode_slots):
            await asyncio.to_thread(convert_ugoira_zip_to_mp4, archive_path, frames, output_path)
        await accept(owner_id, token, output_path)
        registered = True
        return {
            "token": token,
            "filename": f"pixiv-ugoira-{token}.mp4",
            "size": output_path.stat().st_size,
            "frameCount": len(frames),
            "url": url,
        }
    except httpx.HTTPStatusError as exc:
        raise ImportFailed(status_code=400, detail=f"Failed to fetch Pixiv animation: HTTP {exc.response.status_code}") from exc
    except httpx.RequestError as exc:
        raise ImportFailed(status_code=400, detail=f"Failed to fetch Pixiv animation: {exc}") from exc
    except (ValueError, zipfile.BadZipFile) as exc:
        raise ImportFailed(status_code=400, detail=str(exc)) from exc
    except RuntimeError as exc:
        raise ImportFailed(status_code=500, detail=str(exc)) from exc
    finally:
        archive_path.unlink(missing_ok=True)
        if not registered:
            output_path.unlink(missing_ok=True)
