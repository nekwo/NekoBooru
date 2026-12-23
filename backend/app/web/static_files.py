"""How long a browser may keep the web app's files, and sending its scripts compressed."""
from __future__ import annotations

import gzip
import os
import re
from html import escape
from pathlib import Path

from starlette.datastructures import Headers
from starlette.responses import FileResponse, Response
from starlette.staticfiles import NotModifiedResponse, StaticFiles

from .browser_policy import page_policy

# Python would look these up in the Windows registry: 0.2 s the first time, and
# whatever another program registered for .js after that.
_MEDIA_TYPES = {
    ".css": "text/css",
    ".html": "text/html",
    ".ico": "image/x-icon",
    ".js": "text/javascript",
    ".png": "image/png",
    ".svg": "image/svg+xml",
    ".woff2": "font/woff2",
}
_TITLE = re.compile(r"<title>.*?</title>", re.IGNORECASE | re.DOTALL)
_COMPRESSED_TYPES = {".js", ".css", ".svg"}
_COMPRESS_FROM_BYTES = 1024


class _TypedFiles(StaticFiles):
    def file_response(self, full_path, stat_result: os.stat_result, scope, status_code: int = 200) -> Response:
        media_type = _MEDIA_TYPES.get(Path(full_path).suffix.lower())
        response = FileResponse(full_path, status_code=status_code, stat_result=stat_result, media_type=media_type)
        if self.is_not_modified(response.headers, Headers(scope=scope)):
            return NotModifiedResponse(response.headers)
        return response


class AssetFiles(_TypedFiles):
    """The build's own files. Their names hold a hash of what is in them, so a copy never goes out of date."""

    def __init__(self, **options):
        super().__init__(**options)
        # Compressed once each; the whole build is under a megabyte.
        self._compressed: dict[tuple[str, int, int], bytes] = {}

    def file_response(self, full_path, stat_result: os.stat_result, scope, status_code: int = 200) -> Response:
        response = super().file_response(full_path, stat_result, scope, status_code)
        response.headers["cache-control"] = "public, max-age=31536000, immutable"
        suffix = Path(full_path).suffix.lower()
        if suffix not in _COMPRESSED_TYPES or stat_result.st_size < _COMPRESS_FROM_BYTES:
            return response
        response.headers.add_vary_header("Accept-Encoding")
        request = Headers(scope=scope)
        if response.status_code != 200 or "range" in request or "gzip" not in request.get("accept-encoding", ""):
            return response
        key = (str(full_path), stat_result.st_mtime_ns, stat_result.st_size)
        content = self._compressed.get(key)
        if content is None:
            content = self._compressed[key] = gzip.compress(Path(full_path).read_bytes(), 9)
        headers = {
            name: response.headers[name] for name in ("cache-control", "vary", "etag", "last-modified")
        }
        # Not byte for byte the file the plain answer's etag names.
        headers["etag"] = f"W/{headers['etag']}"
        headers["content-encoding"] = "gzip"
        return Response(content, headers=headers, media_type=response.media_type)


class PageFiles(_TypedFiles):
    """index.html and the icons: asked for each time, so an update of the app is picked up at once."""

    def file_response(self, full_path, stat_result: os.stat_result, scope, status_code: int = 200) -> Response:
        response = super().file_response(full_path, stat_result, scope, status_code)
        response.headers["cache-control"] = "no-cache"
        if Path(full_path).suffix.lower() == ".html":
            # With "not modified" as well: a browser takes the headers of that answer for its copy.
            response.headers["content-security-policy"] = page_policy(Path(full_path), stat_result)
        return response

    def page_about(self, page: Path, title: str | None, names: dict[str, str], status_code: int) -> Response:
        """The page with a title of its own and ``<meta name=... content=...>`` for each of ``names``.

        Without an etag: what is said here changes while the file does not.
        """
        html = page.read_text(encoding="utf-8")
        known = _TITLE.search(html)
        head = f"<title>{escape(title)}</title>" if title else known.group() if known else ""
        head += "".join(f'<meta name="{escape(name)}" content="{escape(content)}">' for name, content in names.items())
        html = _TITLE.sub(lambda _: head, html, count=1)
        policy = page_policy(page, page.stat())
        headers = {"cache-control": "no-cache", "content-security-policy": policy}
        return Response(html, status_code=status_code, headers=headers, media_type="text/html")
