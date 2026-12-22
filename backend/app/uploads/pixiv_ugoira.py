"""A Pixiv animation (ugoira): its frame ZIP downloaded and saved as an MP4."""
from __future__ import annotations

import asyncio
import uuid
import zipfile

import httpx

from ..core import settings
from ..media import (
    check_ffmpeg_available,
    convert_ugoira_zip_to_mp4,
    normalize_frames,
    register_upload,
    validate_pixiv_ugoira_url,
)
from .public_fetch import public_client
from .remote_files import ImportFailed, save_response


async def import_pixiv_ugoira(url: str, frames: list[dict], owner_id: int) -> dict:
    """Download a trusted Pixiv frame ZIP, and return an upload token of ``owner_id``'s for the MP4."""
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
        async with public_client(timeout) as client:
            async with client.stream("GET", url, headers={
                "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/120 Safari/537.36",
                "Accept": "application/zip,application/octet-stream,*/*",
                "Referer": "https://www.pixiv.net/",
            }) as response:
                response.raise_for_status()
                validate_pixiv_ugoira_url(str(response.url))
                await save_response(
                    response, archive_path, limit=512 * 1024 * 1024, too_large="Pixiv animation archive is too large"
                )

        await asyncio.to_thread(convert_ugoira_zip_to_mp4, archive_path, frames, output_path)
        register_upload(token, output_path, owner_id)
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
