"""What a pasted video address is: its site, and the title, length and sizes yt-dlp reads."""
from __future__ import annotations

import math
import re
import threading
from urllib.parse import parse_qs, urlparse

from ..accounts import without_server_paths
from ..core import public_client
from .job_state import JobCancelled, JobError
from .media_sites import BROWSER_USER_AGENT
from .ytdlp import YtdlpFailed, run_ytdlp


SUPPORTED_HOSTS = {
    "youtube.com": "youtube",
    "youtu.be": "youtube",
    "rumble.com": "rumble",
    "odysee.com": "odysee",
    "lbry.tv": "odysee",
    "reddit.com": "reddit",
    "redd.it": "reddit",
}
PROVIDER_EXTRACTORS = {
    "youtube": {"youtube", "youtube:clip"},
    "rumble": {"rumble", "rumbleembed"},
    "odysee": {"lbry"},
    "reddit": {"reddit"},
}


def provider_for_url(raw_url: str) -> str:
    try:
        parsed = urlparse(raw_url.strip())
    except Exception as exc:
        raise JobError("invalid_url", "Enter a valid video URL.") from exc
    if parsed.scheme not in {"http", "https"} or not parsed.hostname:
        raise JobError("invalid_url", "Only HTTP and HTTPS video URLs are supported.")
    host = parsed.hostname.lower().rstrip(".")
    if parse_qs(parsed.query).get("list"):
        raise JobError("playlist_not_supported", "Choose one video URL without a playlist parameter.")
    for suffix, provider in SUPPORTED_HOSTS.items():
        if host == suffix or host.endswith(f".{suffix}"):
            return provider
    raise JobError("unsupported_provider", "Clip editing supports YouTube, Rumble, Odysee, and Reddit URLs.")


def uploader_tag(provider: str, handle: str | None) -> str | None:
    # Like the booru imports' uploader tags: youtube_user_thebluehorizon_ai for @thebluehorizon_ai.
    name = re.sub(r"[^a-z0-9_]+", "_", str(handle or "").strip().lstrip("@").lower()).strip("_")
    return f"{provider}_user_{name}" if name else None


async def resolve_reddit_link(url: str) -> str:
    """yt-dlp only knows /comments/ permalinks; share links (/r/x/s/<id>) and v.redd.it ids redirect to one."""
    parsed = urlparse(url)
    host = (parsed.hostname or "").lower()
    if host.endswith("reddit.com") and "/comments/" in parsed.path:
        return url
    try:
        async with public_client(20) as client:
            response = await client.head(url, headers={"User-Agent": BROWSER_USER_AGENT})
            response.raise_for_status()
            resolved = str(response.url)
    except Exception as exc:
        raise JobError("probe_failed", f"Could not resolve this Reddit link: {exc}", retryable=True) from exc
    if provider_for_url(resolved) != "reddit" or "/comments/" not in urlparse(resolved).path:
        raise JobError("unsupported_provider", "This Reddit link does not point to a post with a video.")
    return resolved


# How yt-dlp says that a site wants a login: the site's own words, then what to type on a command line.
_WANTS_SIGN_IN = re.compile(r"^(?:ERROR: )?(?:\[[^\]]+\] )?(?:[\w-]+: )?(.*?)\s*Use --cookies", re.DOTALL)


def refused_by_site(code: str, what: str, exc: YtdlpFailed, *, signed_in: bool) -> JobError:
    """Why yt-dlp could not have it: "sign_in_needed" when a login may help, else ``code``."""
    said = without_server_paths(str(exc))
    if exc.kind == "no_javascript":
        return JobError(
            "javascript_missing",
            said,
            retryable=True,
            remediation="Install Deno from deno.com, or Node.js 22 or newer, on the computer NekoBooru runs on, then press Retry. "
            "If it still says this, close NekoBooru and start it again.",
        )
    if wanted := _WANTS_SIGN_IN.match(said):
        return JobError(
            "sign_in_needed",
            f"The site wants you to be signed in for this video. It says: {wanted[1]}",
            retryable=True,
            remediation="The sign-in that was used is not enough. Check that you can watch the video in your browser."
            if signed_in else "An admin can also save a cookies file for video sites in Settings, under Uploads.",
        )
    if "DRM protected" in said:
        return JobError("drm_not_supported", "The site only gives out this video with copy protection (DRM), so it cannot be downloaded.", retryable=True)
    return JobError(code, f"{what}: {said}", retryable=True, remediation="Update yt-dlp in Settings.")


def probe_source(url: str, expected_provider: str, cookies: str | None = None, cancel: threading.Event | None = None) -> dict:
    def check() -> None:
        if cancel and cancel.is_set():
            raise JobCancelled()

    opts = {
        "quiet": True,
        "no_warnings": True,
        "noplaylist": True,
        "skip_download": True,
        "socket_timeout": 30,
        "retries": 2,
        "extract_flat": False,
    }
    try:
        info = run_ytdlp("read", url=url, options=opts, cookies=cookies, check=check)
    except YtdlpFailed as exc:
        if exc.kind == "not_installed":
            raise JobError("ytdlp_missing", "yt-dlp is not installed.", remediation="Install or update yt-dlp in Settings.") from exc
        raise refused_by_site("probe_failed", "Could not read this video", exc, signed_in=bool(cookies)) from exc
    if not info or info.get("_type") in {"playlist", "multi_video"} or info.get("entries"):
        raise JobError("playlist_not_supported", "Choose one video, not a playlist or channel.")
    extractor = str(info.get("extractor") or info.get("extractor_key") or "").lower()
    if extractor not in PROVIDER_EXTRACTORS[expected_provider]:
        raise JobError("extractor_mismatch", "The URL did not resolve through the expected video provider.")
    if info.get("is_live") or info.get("live_status") in {"is_live", "is_upcoming"}:
        raise JobError("live_not_supported", "Live and upcoming broadcasts cannot be clipped.")
    duration = info.get("duration")
    if not duration or not math.isfinite(float(duration)):
        raise JobError("duration_unknown", "The source does not expose a finite duration.")
    formats = info.get("formats") or []
    if formats and all(fmt.get("has_drm") for fmt in formats):
        raise JobError("drm_not_supported", "DRM-protected video cannot be processed.")
    requested_formats = info.get("requested_formats") or info.get("requested_downloads") or []
    safe_formats = [
        {
            "formatId": fmt.get("format_id"),
            "extension": fmt.get("ext"),
            "width": fmt.get("width"),
            "height": fmt.get("height"),
            "videoCodec": fmt.get("vcodec"),
            "audioCodec": fmt.get("acodec"),
        }
        for fmt in requested_formats
        if isinstance(fmt, dict)
    ]
    available_dimensions = sorted(
        {
            (int(fmt["width"]), int(fmt["height"]))
            for fmt in formats
            if fmt.get("vcodec") not in {None, "none"} and fmt.get("width") and fmt.get("height")
        },
        key=lambda item: item[0] * item[1],
    )
    canonical_url = info.get("webpage_url") or url
    if provider_for_url(canonical_url) != expected_provider:
        raise JobError("redirect_host_mismatch", "The video redirected to an unsupported provider.")
    return {
        "provider": expected_provider,
        "extractor": extractor,
        "canonicalUrl": canonical_url,
        "title": info.get("title") or "video",
        "uploader": info.get("uploader") or info.get("channel"),
        "uploaderId": info.get("uploader_id"),
        "uploaderTag": uploader_tag(expected_provider, info.get("uploader_id") or info.get("uploader")),
        "videoId": info.get("id"),
        "duration": float(duration),
        "durationMs": round(float(duration) * 1000),
        "thumbnail": info.get("thumbnail"),
        "width": info.get("width"),
        "height": info.get("height"),
        "availableDimensions": [{"width": width, "height": height} for width, height in available_dimensions],
        "selectedFormats": safe_formats,
    }
