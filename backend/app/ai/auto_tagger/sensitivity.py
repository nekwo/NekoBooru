"""How sensitive a picture is: a model's rating scores or words turned into safe, sketchy or unsafe."""
from __future__ import annotations

from typing import Any

from ...core import normalize_tag
from .core import AutoTagOptions


# Mildest first.
_LABELS = ("safe", "sketchy", "unsafe")


def safety_from_rating(rating: dict[str, float], opts: AutoTagOptions) -> str | None:
    """One model's verdict on one picture, or None when it is unsure.

    Booru ratings: explicit is sex, questionable is nudity, sensitive is
    suggestive, general is safe. Nudity or sex makes a post unsafe.

    The model's strongest score decides which verdicts are possible, because some
    models (Camie, CL) score each rating on its own: an ordinary picture gets
    general 0.98 and still 0.2 to 0.3 on the other three, which add up. The verdict
    also loosens a post (promote_safety), so "safe" needs general to be the
    strongest and at least 0.5.
    """
    def score(name: str) -> float:
        return max(rating.get(name, 0.0), rating.get(f"rating_{name}", 0.0))

    explicit, questionable, general = score("explicit"), score("questionable"), score("general")
    sensitive = max(score("sensitive"), rating.get("sensitive_content", 0.0))
    nsfw = explicit + questionable
    strongest = max(explicit, questionable, sensitive, general)
    if strongest == general:
        return "safe" if general >= 0.5 else None
    if strongest > sensitive and nsfw >= opts.unsafeThreshold:
        return "unsafe"
    if nsfw + sensitive >= max(opts.sketchyThreshold, 0.65):
        return "sketchy"
    return None


def safety_from_models(verdicts: list[str | None]) -> str | None:
    """The middle verdict, so no single model decides against the others.

    Models without a verdict do not count. Between two, the milder one, except
    that safe against unsafe is sketchy.
    """
    ranks = sorted(_LABELS.index(verdict) for verdict in verdicts if verdict)
    if not ranks:
        return None
    middle = len(ranks) // 2
    return _LABELS[ranks[middle] if len(ranks) % 2 else (ranks[middle - 1] + ranks[middle]) // 2]


def safety_from_frames(verdicts: list[str | None]) -> str | None:
    """A video's verdict: the strictest that two frames reach, as its tags need two frames.

    A single stricter frame does not mark the video, but it does stop it from being called safe.
    """
    if len(verdicts) == 1:
        return verdicts[0]
    ranks = sorted((_LABELS.index(verdict) for verdict in verdicts if verdict), reverse=True)
    if len(ranks) < 2 or (ranks[1] == 0 and ranks[0] > 0):
        return None
    return _LABELS[ranks[1]]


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
