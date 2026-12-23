"""What another NekoBooru says, made safe to keep and to show.

Every field is taken by its name, checked and cut to a length; whatever else an answer
holds is left out. Its addresses are never used: files are asked for by their hash,
through our own server.
"""
from __future__ import annotations

import math
import re
from datetime import datetime, timezone

from ..media import EXTENSIONS_BY_TYPE
from ..models import SAFETY_LEVELS

MOST_POSTS = 100
MOST_PAGES = 1000

_MOST_TAGS = 500
_MOST_NUMBER = 2**53  # what every JSON reader keeps exactly
_EXTENSIONS = {extension for extensions in EXTENSIONS_BY_TYPE.values() for extension in extensions}
_SHA256 = re.compile(r"[0-9a-f]{64}")
_MD5 = re.compile(r"[0-9a-f]{32}")
_COLOR = re.compile(r"#[0-9a-fA-F]{6}")
_THUMB_VERSION = re.compile(r"\?v=[0-9]{1,9}$")
_WEB_ADDRESS = re.compile(r"https?://\S{1,1990}", re.IGNORECASE)
_SCHEME = re.compile(r"[a-z][a-z0-9+.-]*:", re.IGNORECASE)
_LINKED_SCHEMES = ("http:", "https:", "mailto:")


def one_line(text: str) -> str:
    """Without what breaks a line, turns the text round or cannot be seen."""
    return " ".join("".join(char if char.isprintable() else " " for char in text).split())


def may_be_a_link(contact: str) -> bool:
    """Whether this may stand where it is shown as a link: a web or e-mail address or plain text, never a script."""
    return not _SCHEME.match(contact) or contact.lower().startswith(_LINKED_SCHEMES)


def line(value: object, most: int) -> str:
    return one_line(value[: most * 2])[:most] if isinstance(value, str) else ""


def about_booru(answer: dict) -> dict:
    """``{title, description, contact, posts, adult}``"""
    description = answer.get("description")
    lines = description[:4000].splitlines() if isinstance(description, str) else []
    contact = line(answer.get("contact"), 300)
    return {
        "title": line(answer.get("title"), 100),
        "description": "\n".join(map(one_line, lines))[:2000].strip(),
        "contact": contact if may_be_a_link(contact) else "",
        "posts": _count(answer.get("posts")) or 0,
        "adult": answer.get("adult") is not False,
    }


def posts_page(answer: dict, media: str) -> dict:
    """``media``: where our own server relays this booru's files."""
    return {
        "posts": [post for raw in rows_of(answer, "posts", MOST_POSTS) if (post := one_post(raw, media))],
        "total": _count(answer.get("total")) or 0,
        "page": _count(answer.get("page")) or 1,
        "pages": min(_count(answer.get("pages")) or 0, MOST_PAGES),
    }


def one_post(raw: object, media: str) -> dict | None:
    """None for what is no post of a file that a library may hold."""
    if not isinstance(raw, dict):
        return None
    post_id, sha256, extension = _count(raw.get("id")), raw.get("sha256"), raw.get("extension")
    if not post_id or not _matches(_SHA256, sha256) or not (isinstance(extension, str) and extension in _EXTENSIONS):
        return None
    source = raw.get("source")
    thumb = raw.get("thumbUrl")
    version = _THUMB_VERSION.search(thumb) if isinstance(thumb, str) else None
    return {
        "id": post_id,
        "sha256": sha256,
        "md5": raw["md5"] if _matches(_MD5, raw.get("md5")) else None,
        "extension": extension,
        "fileSize": _count(raw.get("fileSize")),
        "width": _count(raw.get("width")),
        "height": _count(raw.get("height")),
        "duration": _seconds(raw.get("duration")),
        "rating": raw["rating"] if raw.get("rating") in SAFETY_LEVELS else "unsafe",
        "tags": [tag for each in rows_of(raw, "tags", _MOST_TAGS) if (tag := _tag(each))],
        "createdAt": _date(raw.get("createdAt")),
        "source": source if _matches(_WEB_ADDRESS, source) and source.isprintable() else None,
        "fileUrl": f"{media}/posts/{sha256}{extension}",
        "thumbUrl": f"{media}/thumbs/{sha256}.jpg{version[0] if version else ''}",
        "fileChanged": raw.get("fileChanged") is not False,
    }


def suggested_tags(answer: dict) -> list[dict]:
    return [
        {**tag, "count": _count(raw.get("count")) or 0}
        for raw in rows_of(answer, "tags", 50) if (tag := _tag(raw))
    ]


def _tag(raw: object) -> dict | None:
    name = line(raw.get("name"), 255) if isinstance(raw, dict) else ""
    if not name:
        return None
    color = raw.get("color")
    return {
        "name": name,
        "displayName": line(raw.get("displayName"), 255) or name.replace("_", " "),
        "category": line(raw.get("category"), 50) or "general",
        "color": color if _matches(_COLOR, color) else "#808080",
    }


def rows_of(answer: dict, key: str, most: int) -> list:
    rows = answer.get(key)
    return rows[:most] if isinstance(rows, list) else []


def _matches(pattern: re.Pattern, value: object) -> bool:
    return isinstance(value, str) and pattern.fullmatch(value) is not None


def _count(value: object) -> int | None:
    return value if type(value) is int and 0 <= value < _MOST_NUMBER else None


def _seconds(value: object) -> float | None:
    if type(value) not in (int, float) or not 0 <= value < _MOST_NUMBER or math.isnan(value):
        return None
    return float(value)


def _date(value: object) -> str | None:
    """As our own dates are: UTC, without saying so."""
    try:
        date = datetime.fromisoformat(value.removesuffix("Z")) if isinstance(value, str) else None
        if date is not None and date.tzinfo is not None:
            date = date.astimezone(timezone.utc).replace(tzinfo=None)
    except (ValueError, OverflowError):
        return None
    return date.isoformat() if date else None
