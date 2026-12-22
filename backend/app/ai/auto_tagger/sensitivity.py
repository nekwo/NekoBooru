"""How sensitive a picture is: a model's rating scores or words turned into safe, sketchy or unsafe."""
from __future__ import annotations

from typing import Any

from ...core import normalize_tag
from .core import AutoTagOptions


def safety_from_rating(rating: dict[str, float], opts: AutoTagOptions) -> str | None:
    # Booru ratings: explicit is sex, questionable is nudity, sensitive is
    # suggestive, general is safe. Nudity or sex makes a post unsafe. The
    # verdict also loosens a post (promote_safety), so "safe" needs the model to
    # actually call the image general; anything in between is no verdict.
    explicit = max(rating.get("explicit", 0.0), rating.get("rating_explicit", 0.0))
    questionable = max(rating.get("questionable", 0.0), rating.get("rating_questionable", 0.0))
    sensitive = max(rating.get("sensitive", 0.0), rating.get("rating_sensitive", 0.0), rating.get("sensitive_content", 0.0))
    general = max(rating.get("general", 0.0), rating.get("rating_general", 0.0))
    nsfw = explicit + questionable
    if nsfw >= opts.unsafeThreshold:
        return "unsafe"
    if nsfw + sensitive >= max(opts.sketchyThreshold, 0.65):
        return "sketchy"
    if general >= 0.5:
        return "safe"
    return None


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


def higher_safety(left: str | None, right: str | None) -> str | None:
    rank = {"safe": 0, "sketchy": 1, "unsafe": 2}
    if not left:
        return right
    if not right:
        return left
    return right if rank.get(right, 0) > rank.get(left, 0) else left
