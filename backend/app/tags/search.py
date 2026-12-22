"""Finding tags by a part of their name."""
from __future__ import annotations

from sqlalchemy import case, func

from ..core import normalize_tag
from ..models import Tag


def _escape_like(value: str) -> str:
    """Escape user text for SQL LIKE patterns that use backslash escaping."""
    return (
        str(value or "")
        .replace("\\", "\\\\")
        .replace("%", "\\%")
        .replace("_", "\\_")
    )


def name_contains(q: str):
    normalized = normalize_tag(q)
    if not normalized:
        return None
    pattern = _escape_like(normalized)
    name = func.lower(Tag.name)
    return name.like(f"%{pattern}%", escape="\\")


def autocomplete_match(q: str, name_parts: bool = False):
    normalized = normalize_tag(q)
    if not normalized:
        return None, None

    pattern = _escape_like(normalized)
    name = func.lower(Tag.name)
    # SQLite's LIKE already ignores ASCII case and its lower() only folds
    # ASCII, so LIKE on the raw column matches exactly what lower(name) LIKE
    # did - minus a lower() call per tag per pattern on every keystroke.
    if name_parts:
        match_condition = Tag.name.like(f"%{pattern}%", escape="\\")
    else:
        # Prefix match, or the term as a whole "_"-separated segment
        # (equal / "_term" suffix / "_term_" infix) in one instr().
        match_condition = Tag.name.like(f"{pattern}%", escape="\\") | (
            func.instr("_" + name + "_", f"_{normalized}_") > 0
        )
    rank = case(
        (name == normalized, 0),
        (name.like(f"{pattern}\\_%", escape="\\"), 1),
        (name.like(f"%\\_{pattern}", escape="\\"), 2),
        (name.like(f"%\\_{pattern}\\_%", escape="\\"), 3),
        (name.like(f"{pattern}%", escape="\\"), 4),
        else_=5,
    )
    return match_condition, rank
