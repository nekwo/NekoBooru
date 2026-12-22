"""Rules every tagger's result goes through: duplicates, excluded tags, media type, safety, and merging into a post."""
from __future__ import annotations

import re
from pathlib import Path
from typing import Any

from .core import (
    AutoTagOptions,
    AutoTagResult,
    DEFAULT_NOISY_TAGS,
    MEDIA_TYPE_TAGS,
    normalize_tag,
    safety_from_rating,
)


def _dedupe_plain_strings(values: list[Any]) -> list[str]:
    out: list[str] = []
    seen: set[str] = set()
    for value in values:
        item = str(value or "").strip()
        if item and item not in seen:
            seen.add(item)
            out.append(item)
    return out


def merge_with_existing(existing: list[str], result: AutoTagResult, opts: AutoTagOptions) -> tuple[list[str], dict[str, str]]:
    excluded = _excluded_tags(opts)
    raw = list(existing or [])
    raw.extend(result.all_tags)
    if opts.addProvenanceTag and result.all_tags:
        raw.append(opts.provenanceTag)

    seen: set[str] = set()
    out: list[str] = []
    categories = dict(result.categories)
    if opts.addProvenanceTag and result.all_tags:
        categories[normalize_tag(opts.provenanceTag)] = "meta"
    for tag in (normalize_tag(t) for t in raw):
        if tag and tag not in excluded and tag not in seen:
            seen.add(tag)
            out.append(tag)
    categories = {tag: category for tag, category in categories.items() if normalize_tag(tag) in seen}
    return out, categories


def promote_safety(current: str, suggested: str | None, opts: AutoTagOptions) -> str:
    # The model's verdict wins in both directions, so a safe post that was
    # rated unsafe by mistake is corrected too. No verdict (the models were
    # unsure or produced no rating) keeps the current rating.
    suggested = normalize_safety_label(suggested)
    if not opts.applySafety or not suggested:
        return current
    return suggested


def normalize_safety_label(value: Any) -> str | None:
    label = normalize_tag(str(value or ""))
    if not label:
        return None
    if label in {"safe", "general", "sfw"}:
        return "safe"
    if label in {
        "sketchy",
        "questionable",
        "sensitive",
        "suggestive",
        "sexually_suggestive",
        "partial_nudity",
        "partial_nude",
        "revealing",
    }:
        return "sketchy"
    if label in {
        "unsafe",
        "explicit",
        "nsfw",
        "nude",
        "nudity",
        "naked",
        "sexual",
        "porn",
        "pornographic",
        "adult",
        "adult_erotic",
        "explicit_sexual",
        "explicit_nsfw_content",
    }:
        return "unsafe"
    return None


def _dedupe_tags(tags: list[str]) -> list[str]:
    seen: set[str] = set()
    out: list[str] = []
    for tag in tags:
        norm = normalize_tag(tag)
        if norm and not _is_frame_metadata_tag(norm) and norm not in seen:
            seen.add(norm)
            out.append(norm)
    return out


def _is_frame_metadata_tag(tag: str) -> bool:
    normalized = normalize_tag(tag)
    if normalized in {"frame", "frames", "sampled_frame", "sampled_frames", "timestamp", "timestamps", "grid", "collage", "contact_sheet", "photo_collage", "image_grid"}:
        return True
    if re.fullmatch(r"frame_\d+", normalized):
        return True
    if re.fullmatch(r"\d+_frames?", normalized):
        return True
    if re.fullmatch(r"(?:one|two|three|four|five|six|seven|eight)_frames?", normalized):
        return True
    if re.fullmatch(r"t_\d+(?:[._]\d+)?s?", normalized):
        return True
    return False


def _excluded_tags(opts: AutoTagOptions) -> set[str]:
    return {normalize_tag(t) for t in [*DEFAULT_NOISY_TAGS, *(opts.excludedTags or [])] if normalize_tag(t)}


def _media_type_tag(path: Path) -> str | None:
    return MEDIA_TYPE_TAGS.get(Path(path).suffix.lower())


def _append_media_type_tag(result: AutoTagResult, path: Path) -> None:
    tag = _media_type_tag(path)
    if not tag:
        return
    result.tags.append(tag)
    result.categories[normalize_tag(tag)] = "meta"


def _apply_tag_filters(result: AutoTagResult, opts: AutoTagOptions) -> AutoTagResult:
    excluded = _excluded_tags(opts)
    result.tags = [tag for tag in _dedupe_tags(result.tags) if tag not in excluded]
    result.character_tags = [tag for tag in _dedupe_tags(result.character_tags) if tag not in excluded]
    result.copyright_tags = [tag for tag in _dedupe_tags(result.copyright_tags) if tag not in excluded]
    allowed = set(result.all_tags)
    result.categories = {
        normalize_tag(tag): category
        for tag, category in result.categories.items()
        if normalize_tag(tag) in allowed
    }
    return result


def _higher_safety(left: str | None, right: str | None) -> str | None:
    rank = {"safe": 0, "sketchy": 1, "unsafe": 2}
    if not left:
        return right
    if not right:
        return left
    return right if rank.get(right, 0) > rank.get(left, 0) else left


def _camie_safety(rating: dict[str, float], opts: AutoTagOptions) -> str | None:
    normalized = {
        "explicit": max(rating.get("explicit", 0.0), rating.get("rating_explicit", 0.0)),
        "questionable": max(rating.get("questionable", 0.0), rating.get("rating_questionable", 0.0)),
        "sensitive": max(rating.get("sensitive", 0.0), rating.get("rating_sensitive", 0.0)),
        "general": max(rating.get("general", 0.0), rating.get("rating_general", 0.0)),
    }
    return safety_from_rating(normalized, opts)
