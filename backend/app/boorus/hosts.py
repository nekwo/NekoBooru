"""Which addresses belong to a booru."""
from __future__ import annotations

from urllib.parse import urlparse

# Their pages, APIs and file hosts are all below these.
_DOMAINS = (
    "donmai.us",
    "gelbooru.com",
    "safebooru.org",
    "sankakucomplex.com",
    "sankaku.app",
    "sankakuapi.com",
    "e621.net",
    "e926.net",
)


def is_booru_address(url: str) -> bool:
    try:
        host = (urlparse(url.strip()).hostname or "").rstrip(".")
    except ValueError:
        return False
    return any(host == domain or host.endswith(f".{domain}") for domain in _DOMAINS)
