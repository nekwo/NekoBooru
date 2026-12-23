"""How a tag name is written: stored form and booru spelling. Text only, no database."""
from __future__ import annotations

import re


def normalize_tag(raw: str) -> str:
    tag = re.sub(r"\s+", "_", str(raw or "").strip().lower())
    tag = re.sub(r"[^\w:.-]+", "_", tag)
    tag = re.sub(r"_+", "_", tag)
    return tag.strip("_")


# match_rank() of a name that has nothing of what was typed as a word or at its beginning.
NO_MATCH = 5


def match_rank(name: str, typed: str) -> int:
    """How well a stored name fits a half-typed one, 0 the best. Suggestions are shown in this order.

    That very tag; one that begins, ends or goes on with it as a whole word; one that begins with its letters.
    """
    if name == typed:
        return 0
    if name.startswith(f"{typed}_"):
        return 1
    if name.endswith(f"_{typed}"):
        return 2
    if f"_{typed}_" in name:
        return 3
    return 4 if name.startswith(typed) else NO_MATCH


def booru_spelling(raw: str) -> str:
    """A tag the way boorus write it: lowercase and underscored, punctuation kept."""
    return re.sub(r"\s+", "_", str(raw or "").strip().lower()).strip("_")


def qualified_display_name(raw: str) -> str | None:
    """The readable spelling of a tag whose punctuation the stored name loses, or None.

    The one rule for typed names, booru names and tagger vocabularies.
    normalize_tag() flattens ``nami_(one_piece)`` to ``nami_one_piece`` and
    ``girls'_frontline`` to ``girls_frontline``. That makes both spellings find
    each other in search, but the UI's fallback (underscores become spaces)
    cannot put the punctuation back. A plain tag's fallback already reads
    correctly, so storing one for it is noise.

    An emoticon gets none: ``>:d`` flattens to ``:d``, which is another tag.
    """
    text = re.sub(r"[\s_]+", " ", str(raw or "").lower()).strip()
    if not re.search(r"[^\w\s:.-]", text) or not re.search(r"[^\W_]{2}", text):
        return None
    return text
