"""What a pasted video address is: its site, and the title, length and sizes yt-dlp reads."""
from __future__ import annotations

import math
import re
import urllib.request
from urllib.parse import parse_qs, urlparse

from ..accounts import without_server_paths
from .job_state import JobError
from .ytdlp import cookie_file, public_youtube_dl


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
_BROWSER_UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0 Safari/537.36"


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


def _resolve_reddit_link(url: str) -> str:
    # yt-dlp only knows /comments/ permalinks; share links (/r/x/s/<id>) and
    # v.redd.it ids redirect to one, so follow the redirect first.
    parsed = urlparse(url)
    host = (parsed.hostname or "").lower()
    if host.endswith("reddit.com") and "/comments/" in parsed.path:
        return url
    request = urllib.request.Request(url, method="HEAD", headers={"User-Agent": _BROWSER_UA})
    try:
        with urllib.request.urlopen(request, timeout=20) as response:
            resolved = response.geturl()
    except Exception as exc:
        raise JobError("probe_failed", f"Could not resolve this Reddit link: {exc}", retryable=True) from exc
    if provider_for_url(resolved) != "reddit" or "/comments/" not in urlparse(resolved).path:
        raise JobError("unsupported_provider", "This Reddit link does not point to a post with a video.")
    return resolved


def probe_source(url: str, expected_provider: str) -> dict:
    try:
        import yt_dlp  # noqa: F401
    except ImportError as exc:
        raise JobError("ytdlp_missing", "yt-dlp is not installed.", remediation="Install or update yt-dlp in Settings.") from exc
    if expected_provider == "reddit":
        url = _resolve_reddit_link(url)
    opts = {
        "quiet": True,
        "no_warnings": True,
        "noplaylist": True,
        "skip_download": True,
        "socket_timeout": 30,
        "retries": 2,
        "extract_flat": False,
    }
    cookiefile = cookie_file()
    if cookiefile:
        opts["cookiefile"] = cookiefile
    try:
        with public_youtube_dl(opts) as ydl:
            info = ydl.extract_info(url, download=False)
    except Exception as exc:
        raise JobError("probe_failed", f"Could not read this video: {without_server_paths(str(exc))}", retryable=True, remediation="Update yt-dlp or configure cookies in Settings.") from exc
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
