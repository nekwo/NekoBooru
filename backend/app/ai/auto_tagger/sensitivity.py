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


def safety_from_models(verdicts: list[str | None], unsafe_seen: bool = False) -> str | None:
    """The middle verdict, but at least sketchy when any of them is unsafe.

    So one model cannot make a post unsafe against the others, and they cannot call it safe
    against that one. Models without a verdict do not count. Between two, the milder one,
    except that safe against unsafe is sketchy. ``unsafe_seen`` says that a verdict these
    were made from was unsafe: one model's on one frame, say.
    """
    ranks = sorted(_LABELS.index(verdict) for verdict in verdicts if verdict)
    verdict = None
    if ranks:
        middle = len(ranks) // 2
        verdict = _LABELS[ranks[middle] if len(ranks) % 2 else (ranks[middle - 1] + ranks[middle]) // 2]
    return _not_safe_if(unsafe_seen or "unsafe" in verdicts, verdict)


def safety_from_frames(verdicts: list[str | None], unsafe_seen: bool = False) -> str | None:
    """A video's verdict: the strictest that two frames reach, as its tags need two frames.

    A single unsafe frame makes it sketchy. A single sketchy one does not mark the video, but it
    does stop it from being called safe. ``unsafe_seen`` as for safety_from_models().
    """
    if len(verdicts) == 1:
        verdict = verdicts[0]
    else:
        ranks = sorted((_LABELS.index(verdict) for verdict in verdicts if verdict), reverse=True)
        verdict = None if len(ranks) < 2 or (ranks[1] == 0 and ranks[0] > 0) else _LABELS[ranks[1]]
    return _not_safe_if(unsafe_seen or "unsafe" in verdicts, verdict)


def _not_safe_if(any_unsafe: bool, verdict: str | None) -> str | None:
    return "sketchy" if any_unsafe and verdict in (None, "safe") else verdict


def promote_safety(
    current: str, suggested: str | None, opts: AutoTagOptions, unsafe_seen: bool = False
) -> str:
    # The model's verdict wins in both directions, so a safe post that was
    # rated unsafe by mistake is corrected too. No verdict (the models were
    # unsure or produced no rating) keeps the current rating. Nor does a verdict
    # that a model or frame disagreed with, saying unsafe, lower an unsafe post.
    suggested = normalize_safety_label(suggested)
    if not opts.applySafety or not suggested or (unsafe_seen and current == "unsafe"):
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
