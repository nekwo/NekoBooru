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


def qualified_display_name(raw: str) -> str | None:
    """The readable spelling of a ``name_(qualifier)`` tag, or None for a plain one.

    normalize_tag() flattens ``nami_(one_piece)`` to ``nami_one_piece``. That
    makes both spellings find each other in search, but the UI's fallback
    (underscores become spaces) cannot put the parentheses back. A plain tag's
    fallback already reads correctly, so storing one for it is noise.
    """
    text = re.sub(r"\s+", " ", str(raw or "").strip().lower())
    if "(" not in text or ")" not in text:
        return None
    return text.replace("_", " ").strip()
