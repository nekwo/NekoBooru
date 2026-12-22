"""The readable tag spellings held in the downloaded model vocabularies."""
from __future__ import annotations

from collections.abc import Callable

from ..core import normalize_tag, qualified_display_name
from .auto_tagger import ONNX_TAGGER_MODEL_IDS, model_cache_status, vocabulary_tags


def vocabulary_names(report: Callable[[str], None]) -> dict[str, list[str]]:
    """Every qualified tag spelling the downloaded model vocabularies know.

    Keyed by the flattened name, so a lookup is the same normalization the
    database rows went through, and valued by the readable display form rather
    than the raw entry - CL writes ``ryuujou (kancolle)`` where WD writes
    ``ryuujou_(kancolle)``, and those are the same spelling, not a disagreement.
    Models that are not downloaded are skipped; having none is a valid install,
    it just means there is nothing to look up. ``report`` gets a line per model.
    """
    found: dict[str, list[str]] = {}

    def offer(raw: str) -> None:
        display = qualified_display_name(raw)
        if not display:
            return
        tag = normalize_tag(raw)
        if tag and display not in found.setdefault(tag, []):
            found[tag].append(display)

    def files_for(model_id: str) -> dict:
        try:
            return model_cache_status(model_id).get("files") or {}
        except Exception as exc:  # noqa: BLE001
            report(f"  {model_id}: cache status unavailable ({exc})")
            return {}

    for model_id in ONNX_TAGGER_MODEL_IDS:
        tags = vocabulary_tags(model_id, files_for(model_id))
        if tags is None:
            report(f"  {model_id}: not downloaded, skipped")
            continue
        before = len(found)
        for name in tags:
            offer(name)
        report(f"  {model_id}: {len(found) - before} new qualified names")

    return found
