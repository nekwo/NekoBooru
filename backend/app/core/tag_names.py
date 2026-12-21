"""How a tag name is written: stored form and booru spelling. Text only, no database."""
from __future__ import annotations

import re


def normalize_tag(raw: str) -> str:
    tag = re.sub(r"\s+", "_", str(raw or "").strip().lower())
    tag = re.sub(r"[^\w:.-]+", "_", tag)
    tag = re.sub(r"_+", "_", tag)
    return tag.strip("_")


def booru_spelling(raw: str) -> str:
    """A tag the way boorus write it: lowercase and underscored, punctuation kept."""
    return re.sub(r"\s+", "_", str(raw or "").strip().lower()).strip("_")
