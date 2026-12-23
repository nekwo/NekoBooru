"""Media imported from a Fediverse post (Mastodon, Misskey and Pleroma families)."""

from __future__ import annotations

import asyncio
import html as html_module
import json
import re
import uuid
from pathlib import Path
from urllib.parse import urlparse

import httpx

from ..accounts import Refusal
from ..core import public_client, read_whole, settings
from ..media import MIME_TO_EXT, MediaRefused, discard_upload
from .media_sites import BROWSER_USER_AGENT
from .remote_files import ImportFailed, file_name, media_extension, parse_web_url, save_response
from .waiting import accept

MISSKEY_FORKS = {"misskey", "calckey", "firefish", "catodon", "iceshrimp", "sharkey", "foundkey", "magnetar"}
PLEROMA_FORKS = {"pleroma", "akkoma"}

# A post with all its answers is far smaller.
_MOST_BYTES = 5 * 1024**2
_SECONDS = 15


async def _ask(client: httpx.AsyncClient, method: str, url: str, **sent) -> tuple[int, object]:
    """The status and the JSON of an answer, None for one that is no success. Whoever answers may be anybody."""

    async def exchange() -> tuple[int, object]:
        async with client.stream(method, url, headers={"Accept-Encoding": "gzip"}, timeout=_SECONDS, **sent) as answer:
            if answer.status_code != 200:
                return answer.status_code, None
            return 200, json.loads(await read_whole(answer, _MOST_BYTES))

    return await asyncio.wait_for(exchange(), _SECONDS)


async def _detect_fediverse_platform(host: str, client: httpx.AsyncClient) -> str:
    """Return 'misskey', 'pleroma', or 'mastodon' based on NodeInfo."""
    try:
        status, info = await _ask(client, "GET", f"https://{host}/.well-known/nodeinfo")
        if status == 200:
            for link in info.get("links", []):
                href = link.get("href")
                if not href:
                    continue
                status, node = await _ask(client, "GET", href)
                if status == 200:
                    name = node.get("software", {}).get("name", "").lower()
                    if name in MISSKEY_FORKS:
                        return "misskey"
                    if name in PLEROMA_FORKS:
                        return "pleroma"
    except Exception:
        pass
    return "mastodon"


async def _fetch_misskey_attachments(host: str, path: str, client: httpx.AsyncClient):
    """Return (attachments, tags, title) for a Misskey note."""
    m = re.search(r'/notes/([a-zA-Z0-9]+)', path)
    if not m:
        raise ImportFailed(status_code=400, detail="Could not extract note ID from Misskey URL")
    note_id = m.group(1)

    status, note = await _ask(client, "POST", f"https://{host}/api/notes/show", json={"noteId": note_id})
    if status != 200:
        raise ImportFailed(status_code=400, detail=f"Failed to fetch Misskey note: HTTP {status}")

    files = note.get("files", [])

    attachments = []
    for f in files:
        media_url = f.get("url")
        if not media_url:
            continue
        mime = f.get("type", "")
        ext = media_extension(mime, urlparse(media_url).path) or ".jpg"
        attachments.append({"url": media_url, "type": mime, "ext": ext})

    text = note.get("text", "") or ""
    tags = re.findall(r'#(\w+)', text)
    clean_text = re.sub(r'#\w+', '', text).strip()[:200]

    return attachments, tags, clean_text


async def _fetch_pleroma_attachments(host: str, path: str, client: httpx.AsyncClient):
    """Return (attachments, tags, title) for a Pleroma/Mastodon status."""
    status_id = path.rstrip("/").split("/")[-1]

    http_status, status = await _ask(client, "GET", f"https://{host}/api/v1/statuses/{status_id}")
    if http_status != 200:
        raise ImportFailed(status_code=400, detail=f"Failed to fetch status: HTTP {http_status}")

    media_attachments = status.get("media_attachments", [])

    attachments = []
    for att in media_attachments:
        media_url = att.get("url")
        if not media_url:
            continue
        pleroma_extra = att.get("pleroma") or {}
        mime = pleroma_extra.get("mime_type", "")
        if not mime:
            ext_from_url = Path(urlparse(media_url).path).suffix.lower()
            mime = {
                ".jpg": "image/jpeg", ".jpeg": "image/jpeg",
                ".png": "image/png", ".gif": "image/gif",
                ".webp": "image/webp", ".mp4": "video/mp4", ".webm": "video/webm",
            }.get(ext_from_url, "")
        ext = media_extension(mime, urlparse(media_url).path) or ".jpg"
        attachments.append({"url": media_url, "type": mime, "ext": ext})

    tags = [t.get("name", "") for t in status.get("tags", []) if t.get("name")]

    content = status.get("content", "") or ""
    clean = re.sub(r'<[^>]+>', ' ', content)
    clean = html_module.unescape(clean).strip()
    clean = re.sub(r'\s+', ' ', clean)[:200]

    return attachments, tags, clean


async def import_fediverse_post(url: str, owner_id: int) -> dict:
    """Download a post's attachments, with an upload token of ``owner_id``'s for each and suggested tags."""
    url = url.strip()

    parsed = parse_web_url(url)
    host = parsed.netloc
    path = parsed.path

    browser_headers = {"User-Agent": BROWSER_USER_AGENT}

    async with public_client(30.0) as client:
        try:
            platform = await _detect_fediverse_platform(host, client)

            if platform == "misskey":
                attachments, tags, title = await _fetch_misskey_attachments(host, path, client)
            else:
                attachments, tags, title = await _fetch_pleroma_attachments(host, path, client)
        except ImportFailed:
            raise
        except Exception as e:
            raise ImportFailed(status_code=400, detail=f"Failed to fetch post: {str(e) or type(e).__name__}")

        if not attachments:
            raise ImportFailed(status_code=404, detail="No media attachments found in this post")

        # Download every attachment and register a token for each
        uploads_result = []
        refused = None
        for att in attachments:
            media_url = att["url"]
            ext = att["ext"]

            try:
                async with client.stream("GET", media_url, headers=browser_headers) as media_resp:
                    media_resp.raise_for_status()

                    # Re-check extension from actual content-type (catches GIF-served-as-mp4 etc.)
                    actual_ct = media_resp.headers.get('content-type', '').split(';')[0].strip()
                    actual_ext = MIME_TO_EXT.get(actual_ct, ext)

                    if actual_ext not in settings.allowed_extensions:
                        continue

                    token = str(uuid.uuid4())
                    temp_path = settings.uploads_dir / f"{token}{actual_ext}"
                    size = await save_response(media_resp, temp_path)

                stored = await accept(owner_id, token, temp_path)
                uploads_result.append({
                    "token": token,
                    "filename": file_name(urlparse(media_url).path, "media", stored.suffix),
                    "size": size,
                })
            except MediaRefused as exc:
                refused = exc
            except (ImportFailed, Refusal) as exc:
                if isinstance(exc, Refusal) or exc.status_code == 507:  # the next one finds no room either
                    for upload in uploads_result:
                        await asyncio.to_thread(discard_upload, upload["token"])
                    raise
            except Exception:
                continue  # Skip individual failed attachments

        if not uploads_result and refused:
            raise ImportFailed(status_code=400, detail=str(refused))
        if not uploads_result:
            raise ImportFailed(status_code=500, detail="Failed to download any media attachments")

        return {
            "uploads": uploads_result,
            "tags": tags,
            "source": url,
            "title": title,
            "platform": platform,
        }
