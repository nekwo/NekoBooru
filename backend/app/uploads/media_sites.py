"""How each site's files must be asked for: address, client name and referer."""
from __future__ import annotations

from urllib.parse import parse_qsl, urlencode, urlparse, urlunparse


# Sankaku's front-ends; every other *.sankakucomplex.com host serves media.
_SANKAKU_FRONTEND_HOSTS = {"chan", "www", "idol", "login", "beta", "legacy", "black", "white"}


def _is_sankaku_media_host(host: str | None) -> bool:
    host = (host or "").lower()
    if not host.endswith(".sankakucomplex.com"):
        return False
    return host.removesuffix(".sankakucomplex.com") not in _SANKAKU_FRONTEND_HOSTS


BROWSER_USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
)
HONEST_MEDIA_USER_AGENT = "NekoBooru/1.0 (original importer)"


def _is_danbooru_host(host: str | None) -> bool:
    host = (host or "").lower()
    return host == "donmai.us" or host.endswith(".donmai.us")


def _is_e621_host(host: str | None) -> bool:
    host = (host or "").lower()
    return host in {"e621.net", "e926.net"} or host.endswith((".e621.net", ".e926.net"))


def media_user_agent(host: str | None) -> str:
    # Danbooru's Cloudflare turns away a browser User-Agent that arrives
    # without a browser's TLS fingerprint (403 challenge page), but serves an
    # honest client name - the one every other Danbooru call here sends too.
    # e621/e926 ask every client to identify itself rather than pose as a
    # browser; that covers their static1.* file hosts too.
    if _is_danbooru_host(host) or _is_e621_host(host):
        return HONEST_MEDIA_USER_AGENT
    return BROWSER_USER_AGENT


def media_referer(host: str | None, referer: str) -> str:
    # Sankaku's CDN answers a chan.sankakucomplex.com (or its own) referer by
    # redirecting to a hotlink placeholder; the sankaku.app front-end's referer
    # gets the real file, whichever Sankaku page the download started from.
    if _is_sankaku_media_host(host):
        return "https://sankaku.app/"
    return referer


def is_sankaku_hotlink_placeholder(final_url) -> bool:
    parsed = urlparse(str(final_url))
    host = (parsed.hostname or "").lower()
    return (host == "sankakucomplex.com" or host.endswith(".sankakucomplex.com")) and parsed.path.endswith("/redirect.png")


def original_media_url(url: str) -> str:
    """Prefer original CDN media variants when a site exposes size parameters."""
    try:
        parsed = urlparse(url)
        host = parsed.netloc.lower()
        if host == "pbs.twimg.com" and "/media/" in parsed.path:
            query = dict(parse_qsl(parsed.query, keep_blank_values=True))
            inferred_format = parsed.path.rsplit(".", 1)[-1].lower() if "." in parsed.path.rsplit("/", 1)[-1] else ""
            if "format" not in query and inferred_format:
                query["format"] = inferred_format
            if "format" in query:
                # name=orig answers only in the upload's own format (jpg or
                # png): the webp X shows everywhere is a 404 as orig, while
                # 4096x4096 is full size in any format.
                fmt = query["format"].lower()
                query["name"] = "orig" if fmt in ("jpg", "png") else "4096x4096"
                return urlunparse(parsed._replace(query=urlencode(query), fragment=""))
    except Exception:
        pass
    return url


def download_key(parsed) -> str:
    host = (parsed.hostname or "").lower()
    # Signed CDN links differ per request only in their query (Sankaku's e,
    # m, and token), so the path alone names the file there.
    if _is_sankaku_media_host(host):
        return f"{host}{parsed.path}"
    return urlunparse(parsed._replace(fragment=""))
