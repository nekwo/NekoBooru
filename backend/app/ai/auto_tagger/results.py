"""What every tagger's result goes through: merging models and frames, excluded tags, and merging into a post."""
from __future__ import annotations

import re
from collections import Counter
from pathlib import Path
from typing import Any

from ...core import normalize_tag
from .core import AutoTagOptions, AutoTagResult
from .sensitivity import safety_from_frames, safety_from_models


MEDIA_TYPE_TAGS = {
    ".jpg": "image",
    ".jpeg": "image",
    ".png": "image",
    ".webp": "image",
    ".gif": "gif",
    ".mp4": "video",
    ".webm": "video",
}

DEFAULT_NOISY_TAGS = {
    "absurdres",
    "best_quality",
    "card_medium",
    "commentary_request",
    "compression_artifacts",
    "high_quality",
    "highres",
    "jpeg_artifacts",
    "low_quality",
    "lowres",
    "medium_quality",
    "outline",
    "signature",
    "text_focus",
    "thumbnail",
    "transparent_background",
    "twitter_username",
    "username",
    "watermark",
    "worst_quality",
}


def dedupe_plain_strings(values: list[Any]) -> list[str]:
    out: list[str] = []
    seen: set[str] = set()
    for value in values:
        item = str(value or "").strip()
        if item and item not in seen:
            seen.add(item)
            out.append(item)
    return out


def merge_with_existing(existing: list[str], result: AutoTagResult, opts: AutoTagOptions) -> tuple[list[str], dict[str, str]]:
    """The post's tags and then the new ones. Excluded tags are never added, but one the post has stays."""
    excluded = _excluded_tags(opts)
    found = list(result.all_tags)
    if opts.addProvenanceTag and found:
        found.append(normalize_tag(opts.provenanceTag))

    seen: set[str] = set()
    out: list[str] = []
    categories = dict(result.categories)
    if opts.addProvenanceTag and result.all_tags:
        categories[normalize_tag(opts.provenanceTag)] = "meta"
    for tag in [*map(normalize_tag, existing or []), *(tag for tag in found if tag not in excluded)]:
        if tag and tag not in seen:
            seen.add(tag)
            out.append(tag)
    categories = {tag: category for tag, category in categories.items() if normalize_tag(tag) in seen}
    return out, categories


def dedupe_tags(tags: list[str]) -> list[str]:
    seen: set[str] = set()
    out: list[str] = []
    for tag in tags:
        norm = normalize_tag(tag)
        if norm and not is_frame_metadata_tag(norm) and norm not in seen:
            seen.add(norm)
            out.append(norm)
    return out


def is_frame_metadata_tag(tag: str) -> bool:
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
    result.tags = [tag for tag in dedupe_tags(result.tags) if tag not in excluded]
    result.character_tags = [tag for tag in dedupe_tags(result.character_tags) if tag not in excluded]
    result.copyright_tags = [tag for tag in dedupe_tags(result.copyright_tags) if tag not in excluded]
    allowed = set(result.all_tags)
    result.categories = {
        normalize_tag(tag): category
        for tag, category in result.categories.items()
        if normalize_tag(tag) in allowed
    }
    return result


def _any_unsafe(results: list[AutoTagResult]) -> bool:
    return any(result.unsafe_seen or result.safety == "unsafe" for result in results if result)


def combine_results(results: list[AutoTagResult]) -> AutoTagResult:
    combined = AutoTagResult(enabled=True)
    evidence_models = []
    errors = []
    for result in results:
        if not result:
            continue
        combined.tags.extend(result.tags)
        combined.character_tags.extend(result.character_tags)
        combined.copyright_tags.extend(result.copyright_tags)
        combined.categories.update(result.categories)
        combined.display_names.update(result.display_names)
        combined.rating.update(result.rating)
        evidence_models.append({
            "model": result.model,
            "error": result.error,
            "durationMs": result.duration_ms,
            "evidence": result.evidence,
        })
        if result.error:
            errors.append(f"{result.model}: {result.error}")
    combined.unsafe_seen = _any_unsafe(results)
    combined.safety = safety_from_models([result.safety for result in results if result], combined.unsafe_seen)
    combined.tags = dedupe_tags(combined.tags)
    combined.character_tags = dedupe_tags(combined.character_tags)
    combined.copyright_tags = dedupe_tags(combined.copyright_tags)
    combined.model = "+".join([result.model for result in results if result and result.model])
    combined.duration_ms = sum(int(result.duration_ms or 0) for result in results if result)
    combined.evidence = {"models": evidence_models, "durationMs": combined.duration_ms}
    combined.error = "; ".join(errors) if errors and not combined.all_tags else None
    return combined


def post_process(result: AutoTagResult, path: Path, opts: AutoTagOptions) -> AutoTagResult:
    _append_media_type_tag(result, path)
    for rule in opts.keywordRules:
        try:
            needle = normalize_tag(rule.get("contains", ""))
            tag = normalize_tag(rule.get("tag", ""))
            scope = str(rule.get("scope", "path"))
            haystack = normalize_tag(str(path if scope == "path" else path.name))
            if needle and tag and needle in haystack:
                result.tags.append(tag)
                result.categories[tag] = "general"
        except Exception:
            continue
    return _apply_tag_filters(result, opts)


def _in_two_frames(frames: list[list[str]], most: int) -> list[str]:
    """The tags at least two frames have, the most frequent first; all of them when there is one frame."""
    counts = Counter(tag for tags in frames for tag in tags)
    ranked = sorted(counts.items(), key=lambda item: (-item[1], item[0]))
    return [tag for tag, count in ranked if count >= 2 or len(frames) == 1][:most]


def merge_frame_results(frame_results: list[tuple[float, AutoTagResult]], opts: AutoTagOptions) -> AutoTagResult:
    rating_max: dict[str, float] = {}
    evidence_frames = []

    for ts, result in frame_results:
        for key, value in result.rating.items():
            rating_max[key] = max(rating_max.get(key, 0.0), float(value))
        evidence_frames.append({
            "timestamp": ts,
            "tags": result.tags[:10],
            "characters": result.character_tags[:10],
            "safety": result.safety,
        })

    results = [result for _, result in frame_results]
    tags = _in_two_frames([result.tags for result in results], opts.maxTags)
    chars = _in_two_frames([result.character_tags for result in results], opts.maxTags)
    copyrights = _in_two_frames([result.copyright_tags for result in results], opts.maxTags)
    if "video" not in tags:
        tags.insert(0, "video")
    unsafe_seen = _any_unsafe(results)
    safety = safety_from_frames([result.safety for result in results], unsafe_seen)
    categories = {
        **{tag: "general" for tag in tags},
        **{tag: "character" for tag in chars},
        **{tag: "copyright" for tag in copyrights},
    }
    display_names: dict[str, str] = {}
    for result in results:
        categories.update({tag: category for tag, category in result.categories.items() if tag in categories})
        display_names.update({tag: name for tag, name in result.display_names.items() if tag in categories})
    return AutoTagResult(
        tags=tags,
        character_tags=chars,
        copyright_tags=copyrights,
        rating=rating_max,
        safety=safety,
        unsafe_seen=unsafe_seen,
        categories=categories,
        display_names=display_names,
        evidence={"kind": "video", "frames": evidence_frames, "rating": rating_max},
        enabled=True,
    )
