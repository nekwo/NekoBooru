"""A video downloaded with yt-dlp from the page it is on."""
from __future__ import annotations

import asyncio
import logging
import re
import uuid
from urllib.parse import urlparse

from ..accounts import Refusal, without_server_paths
from ..core import public_client, settings
from ..media import MIME_TO_EXT, MediaRefused
from .media_sites import BROWSER_USER_AGENT
from .remote_files import ImportFailed, parse_web_url, require_room
from .url_download import download_url
from .waiting import accept
from .ytdlp import YtdlpFailed, run_ytdlp_for_request, saved_cookies

logger = logging.getLogger(__name__)


def _error_detail(message: str, url: str, raw_error: str, version: str) -> dict:
    parsed = urlparse(url)
    return {
        "message": message,
        "host": parsed.netloc,
        "path": parsed.path or "/",
        "ytDlpVersion": version,
        "hint": "Try updating yt-dlp, uploading cookies for login-gated sites, or right-clicking the actual media element instead of the page.",
        "rawError": raw_error[:1000],
    }


# What a site says when the logged-in account itself is refused, rather than
# the post: X answers a suspended or locked account this way for every tweet.
_ACCOUNT_REFUSAL = re.compile(
    r"account is (?:suspended|locked|temporarily locked)|not permitted to access this feature",
    re.IGNORECASE,
)


def _is_account_refusal(message: str) -> bool:
    return bool(_ACCOUNT_REFUSAL.search(message or ""))


async def download_with_ytdlp(url: str, owner_id: int, *, cookies: str | None = None) -> dict:
    """Download a video and return an upload token of ``owner_id``'s for it."""
    url = url.strip()
    parse_web_url(url)

    # If the URL points directly to a media file (e.g. a GIF), skip yt-dlp
    # and download it as-is to preserve the original format.
    try:
        async with public_client(10.0) as check_client:
            head_resp = await check_client.head(url, headers={"User-Agent": BROWSER_USER_AGENT})
            ct = head_resp.headers.get('content-type', '').split(';')[0].strip()
            if ct in MIME_TO_EXT:
                return await download_url(url, owner_id)
    except Exception as exc:
        if isinstance(exc, Refusal) or isinstance(exc, ImportFailed) and exc.status_code == 413:
            raise  # yt-dlp would download the same file again
        # HEAD check failed — fall through to yt-dlp

    # Generate unique token
    token = str(uuid.uuid4())
    most = settings.max_direct_upload_size
    too_large = ImportFailed(413, f"The video is larger than the limit of {most // 1024**2} MB")
    accepted = False

    try:
        # Configure yt-dlp options
        ydl_opts = {
            # The last two alternatives take a stream that ships video and
            # audio apart under other names, as an X HLS playlist does.
            'format': 'bestvideo[height<=1080][ext=mp4]+bestaudio[ext=m4a]/best[height<=1080][ext=mp4]/best[ext=mp4]/bestvideo[height<=1080]+bestaudio/best',
            'outtmpl': str(settings.uploads_dir / f'{token}.%(ext)s'),
            'quiet': True,
            'no_warnings': True,
            'extract_flat': False,
            'noplaylist': True,  # Only download single video, not playlists
            'merge_output_format': 'mp4',  # Prefer mp4 output
        }

        # Prefer one-shot cookies supplied by the browser extension for locked
        # X/Twitter posts.
        if cookies and len(cookies) > 1024 * 1024:
            raise ImportFailed(status_code=400, detail="Cookie payload is too large")
        cookies = cookies or await saved_cookies(owner_id)
        try:
            info = await _download(url, ydl_opts, most, cookies)
        except YtdlpFailed as exc:
            # A suspended or locked account is refused even for public
            # posts, which yt-dlp can still read logged out.
            if not cookies or not _is_account_refusal(str(exc)):
                raise
            logger.info("yt-dlp: account cookies refused for %s, retrying logged out", urlparse(url).netloc)
            info = await _download(url, ydl_opts, most, None)
        title = info.get("title") or "video"

        # Find the downloaded file (extension may vary)
        downloaded_file = None
        for ext in ['mp4', 'webm', 'mkv', 'mov', 'avi']:
            potential_path = settings.uploads_dir / f"{token}.{ext}"
            if potential_path.exists():
                downloaded_file = potential_path
                break

        if not downloaded_file:
            raise ImportFailed(status_code=500, detail="Download completed but file not found")
        if downloaded_file.stat().st_size > most:
            raise too_large

        # Rename to correct extension if needed
        actual_ext = downloaded_file.suffix.lower()
        if actual_ext not in settings.allowed_extensions:
            raise ImportFailed(
                status_code=400,
                detail=f"Downloaded format {actual_ext} not supported. Allowed: {settings.allowed_extensions}"
            )

        downloaded_file = await accept(owner_id, token, downloaded_file)
        accepted = True
        actual_ext = downloaded_file.suffix

        # Generate filename from title
        safe_title = "".join(c for c in title if c.isalnum() or c in ' -_').strip()[:100]
        filename = f"{safe_title}{actual_ext}" if safe_title else f"video{actual_ext}"

        return {
            "token": token,
            "filename": filename,
            "title": title,
            "thumbnail": info.get('thumbnail'),
            "duration": info.get('duration'),
            "uploader": info.get('uploader'),
        }

    except (ImportFailed, Refusal):
        raise
    except MediaRefused as exc:
        raise ImportFailed(status_code=400, detail=str(exc)) from exc
    except Exception as e:
        failed = e if isinstance(e, YtdlpFailed) else YtdlpFailed("failed", str(e))
        if failed.kind == "not_installed":
            raise ImportFailed(status_code=500, detail="yt-dlp is not installed. Run: pip install yt-dlp") from e
        if failed.kind == "too_large":
            raise too_large from e
        version = failed.version
        error_msg = without_server_paths(str(failed))  # what the site said, but also where its files are
        logger.warning("yt-dlp failed for host=%s path=%s error=%s", urlparse(url).netloc, urlparse(url).path, error_msg)
        if "Unsupported URL" in error_msg:
            raise ImportFailed(
                status_code=400,
                detail=_error_detail("This URL is not supported by yt-dlp", url, error_msg, version),
            )
        elif "Private video" in error_msg or "Video unavailable" in error_msg:
            raise ImportFailed(
                status_code=400,
                detail=_error_detail("Video is private or unavailable", url, error_msg, version),
            )
        elif "Sign in" in error_msg or "login" in error_msg.lower():
            raise ImportFailed(
                status_code=400,
                detail=_error_detail("This video requires login to access", url, error_msg, version),
            )
        else:
            raise ImportFailed(
                status_code=500,
                detail=_error_detail(f"Failed to download video: {error_msg}", url, error_msg, version),
            )
    finally:
        if not accepted:
            await asyncio.to_thread(_remove_what_came, token)


async def _download(url: str, options: dict, most: int, cookies: str | None) -> dict:
    return await run_ytdlp_for_request(
        "download", url=url, options=options, most_bytes=most, cookies=cookies, check=require_room
    )


def _remove_what_came(token: str) -> None:
    """Also the parts of a stream and the picture and sound before they are joined."""
    for path in settings.uploads_dir.glob(f"{token}.*"):
        try:
            path.unlink(missing_ok=True)
        except OSError:  # still open, on Windows: it goes with the abandoned uploads
            logger.warning("Could not remove %s yet", path.name)
