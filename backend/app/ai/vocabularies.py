"""The readable tag spellings held in the downloaded model vocabularies."""
from __future__ import annotations

import json
from collections.abc import Callable
from pathlib import Path

from ..core import normalize_tag, qualified_display_name
from .auto_tagger import (
    CL_VOCAB_FILE,
    HARUKA_METADATA_FILE,
    _cached_file,
    _cached_tag_metadata_file,
    _read_cl_vocabulary,
    _read_haruka_metadata,
    _read_tag_rows_from_csv,
    _read_tag_rows_from_json,
    model_cache_status,
)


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

    # wd and pixai both ship a selected_tags.csv; the shared reader handles the
    # column-name differences between them.
    for model_id in ("wd", "pixai"):
        path = _cached_tag_metadata_file(files_for(model_id))
        if not path:
            report(f"  {model_id}: not downloaded, skipped")
            continue
        before = len(found)
        if str(path).lower().endswith(".json"):
            with open(path, encoding="utf-8") as fh:
                rows = _read_tag_rows_from_json(json.load(fh))
        else:
            with open(path, encoding="utf-8") as fh:
                rows = _read_tag_rows_from_csv(fh)
        for name, _category in rows:
            offer(name)
        report(f"  {model_id}: {len(found) - before} new qualified names")

    metadata_path = _cached_file(files_for("camie"), "camie-tagger-v2-metadata.json")
    if metadata_path:
        before = len(found)
        with open(metadata_path, encoding="utf-8") as fh:
            metadata = json.load(fh)
        mapping = ((metadata.get("dataset_info") or {}).get("tag_mapping") or {})
        for raw in (mapping.get("idx_to_tag") or {}).values():
            offer(str(raw))
        report(f"  camie: {len(found) - before} new qualified names")
    else:
        report("  camie: not downloaded, skipped")

    vocab_path = _cached_file(files_for("cl"), CL_VOCAB_FILE)
    if vocab_path:
        before = len(found)
        idx_to_tag, _categories = _read_cl_vocabulary(Path(vocab_path))
        for raw in idx_to_tag.values():
            offer(str(raw))
        report(f"  cl: {len(found) - before} new qualified names")
    else:
        report("  cl: not downloaded, skipped")

    haruka_path = _cached_file(files_for("haruka"), HARUKA_METADATA_FILE)
    if haruka_path:
        before = len(found)
        names, _categories, _size = _read_haruka_metadata(Path(haruka_path))
        for raw in names:
            offer(raw)
        report(f"  haruka: {len(found) - before} new qualified names")
    else:
        report("  haruka: not downloaded, skipped")

    return found
