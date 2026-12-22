"""An optional CDN in front of the stored pictures: its settings, and the links that lead to it.

A CDN cannot sign in, so a link carries a signature in place of that. Everybody
gets the same link for a while, or each would have a copy of their own there. A
link is good for ``link_hours`` at the most and for half of that at the least.
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import re
import secrets
import time
from collections.abc import Callable
from dataclasses import asdict, dataclass, field, replace
from urllib.parse import urlsplit

from sqlalchemy import exists, select
from sqlalchemy.orm import Session

from ..accounts import Refusal
from ..core import SettingsManager, settings
from ..media import CDN_PATH, StoredFile, original, thumbnail
from ..models import Post, User

MOST_LINK_HOURS = 7 * 24
_POSTS, _THUMBS = "posts", "thumbs"
# A thumbnail for the admin's test, which works before the CDN is turned on.
_TRIAL, _TRIAL_SECONDS = "trial", 10 * 60
_NAME = re.compile(r"([0-9a-f]{64})(?:\.\d+)?(\.[a-z0-9]+)")


@dataclass(frozen=True)
class ImageCdn:
    enabled: bool = False
    address: str = ""
    link_hours: int = 24
    cloudflare_zone: str = ""
    cloudflare_token: str = field(default="", repr=False)
    key: str = field(default="", repr=False)

    @property
    def can_clear(self) -> bool:
        return bool(self.cloudflare_zone and self.cloudflare_token)

    def link(self, kind: str, name: str, expires: int) -> str:
        return f"{self.address}{CDN_PATH}{expires}/{self._signature(kind, name, str(expires))}/{kind}/{name}"

    def signed(self, kind: str, name: str, expires: str, signature: str) -> bool:
        right = self._signature(kind, name, expires).encode()
        return bool(self.key) and hmac.compare_digest(right, signature.encode())

    def _signature(self, kind: str, name: str, expires: str) -> str:
        digest = hmac.new(self.key.encode(), f"{kind}/{name}/{expires}".encode(), hashlib.sha256).digest()
        return base64.urlsafe_b64encode(digest).decode().rstrip("=")


@dataclass(frozen=True)
class OpenedLink:
    file: StoredFile
    seconds_left: int


def current_image_cdn() -> ImageCdn:
    """As an admin set it."""
    return ImageCdn(**SettingsManager(settings.config_file).get_image_cdn())


def save_image_cdn(*, enabled: bool, address: str, link_hours: int, zone: str, token: str | None) -> ImageCdn:
    """No ``token`` keeps the one there is; without a zone it is forgotten. Raises Refusal."""
    address, zone = address.strip().rstrip("/"), zone.strip()
    if address:
        _require_https_address(address)
    elif enabled:
        raise Refusal(422, "address_needed", "Enter the address of the CDN first.")
    # It becomes part of an address that is asked with the token.
    if zone and not re.fullmatch(r"[0-9a-fA-F]{32}", zone):
        raise Refusal(422, "zone_wrong", "A Cloudflare zone ID is 32 letters and digits. It is on the overview page of the domain.")
    before = current_image_cdn()
    return _store(replace(
        before, enabled=enabled, address=address, link_hours=link_hours, cloudflare_zone=zone,
        cloudflare_token=(token or "").strip() or before.cloudflare_token if zone else "",
        key=before.key or _new_key(),
    ))


def renew_key() -> ImageCdn:
    """From now on no link given out before works."""
    return _store(replace(current_image_cdn(), key=_new_key()))


def picture_links() -> Callable[[Post], dict[str, str]]:
    """What gives the addresses in an answer that a browser shows: nothing, for the post's own, while there is no CDN."""
    cdn = current_image_cdn()
    if not cdn.enabled:
        return lambda _post: {}
    step = cdn.link_hours * 3600 // 2
    expires = (int(time.time()) // step + 2) * step

    def links(post: Post) -> dict[str, str]:
        if post.deleted_at is not None:  # no link opens it; its library still shows it, to be restored
            return {}
        return {
            "contentUrl": cdn.link(_POSTS, f"{post.sha256}{post.extension}", expires),
            # The version makes it another address, as in Post.thumb_url.
            "thumbUrl": cdn.link(_THUMBS, f"{post.sha256}.{post.thumb_version or 0}.jpg", expires),
        }

    return links


def trial_link(cdn: ImageCdn, sha256: str) -> str:
    return cdn.link(_TRIAL, f"{sha256}.jpg", int(time.time()) + _TRIAL_SECONDS)


def open_link(db: Session, expires: str, signature: str, kind: str, name: str) -> OpenedLink | None:
    """The file a link leads to, or None: changed, run out, from elsewhere, or nobody has the picture any more."""
    cdn = current_image_cdn()
    if not cdn.signed(kind, name, expires, signature) or not (cdn.enabled or kind == _TRIAL):
        return None
    # Only this server signs, so the rest is as it made it.
    seconds_left = int(expires) - int(time.time())
    found = _NAME.fullmatch(name)
    if seconds_left <= 0 or found is None:
        return None
    sha256, extension = found.groups()
    has_file = [Post.sha256 == sha256, Post.deleted_at.is_(None), Post.owner_id == User.id, User.is_active.is_(True)]
    if kind == _POSTS:
        has_file.append(Post.extension == extension)
    if not db.scalar(select(exists().where(*has_file))):
        return None
    return OpenedLink(original(sha256, extension) if kind == _POSTS else thumbnail(sha256), seconds_left)


def _store(cdn: ImageCdn) -> ImageCdn:
    SettingsManager(settings.config_file).set_image_cdn(asdict(cdn))
    return cdn


def _new_key() -> str:
    return secrets.token_urlsafe(32)


def _require_https_address(address: str) -> None:
    try:
        parts = urlsplit(address)
        valid = parts.scheme == "https" and parts.hostname and not re.search(r"[\s?#@\\\"'<>;,]", address)
        parts.port  # noqa: B018 - raises for one that is none
    except ValueError:
        valid = False
    if not valid:
        raise Refusal(422, "address_wrong", "The address of the CDN has to be a full one that starts with https://, such as https://pictures.example.com.")
