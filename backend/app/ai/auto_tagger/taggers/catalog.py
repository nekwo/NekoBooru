"""Every tagger by its model id, and the tags each one knows."""
from __future__ import annotations

import json
from pathlib import Path

from ..registry import CAMIE_METADATA_FILE, CL_VOCAB_FILE, HARUKA_LITE_CONFIG_FILE, HARUKA_METADATA_FILE
from .haruka_lite import _haruka_lite_tagger, _read_haruka_lite_vocabulary
from .haruka_tagger import _haruka_tagger, _read_haruka_metadata
from .media_taggers import ocr_tagger, _qwen_gguf_q4_tagger, _qwen_gguf_q8_tagger, _qwen_tagger, whisper_tagger
from .onnx_inputs import _cached_file, _cached_tag_metadata_file, _read_cl_vocabulary, _read_pixai_tag_rows
from .onnx_taggers import _camie_tagger, _cl_tagger, _pixai_tagger, wd_tagger


_TAGGERS = {
    "wd": wd_tagger,
    "pixai": _pixai_tagger,
    "camie": _camie_tagger,
    "cl": _cl_tagger,
    "haruka": _haruka_tagger,
    "haruka_lite": _haruka_lite_tagger,
    "ocr": ocr_tagger,
    "whisper": whisper_tagger,
    "qwen": _qwen_tagger,
    "qwen_gguf_q4": _qwen_gguf_q4_tagger,
    "qwen_gguf_q8": _qwen_gguf_q8_tagger,
}


def tagger_for_model(model_id: str):
    if model_id not in _TAGGERS:
        raise ValueError(f"Unknown model: {model_id}")
    return _TAGGERS[model_id]


def vocabulary_tags(model_id: str, files: dict) -> list[str] | None:
    """Every tag a tagger knows, as its vocabulary spells it, read from its cached ``files``.

    None when the vocabulary is not downloaded.
    """
    if model_id in {"wd", "pixai"}:
        path = _cached_tag_metadata_file(files)
        return [name for name, _category in _read_pixai_tag_rows(Path(path))] if path else None
    filename = {
        "camie": CAMIE_METADATA_FILE, "cl": CL_VOCAB_FILE, "haruka": HARUKA_METADATA_FILE,
        "haruka_lite": HARUKA_LITE_CONFIG_FILE,
    }[model_id]
    path = _cached_file(files, filename)
    if not path:
        return None
    if model_id == "cl":
        return list(_read_cl_vocabulary(Path(path))[0].values())
    if model_id == "haruka":
        return _read_haruka_metadata(Path(path))[0]
    if model_id == "haruka_lite":
        return _read_haruka_lite_vocabulary(Path(path))[0]
    mapping = (json.loads(Path(path).read_text(encoding="utf-8")).get("dataset_info") or {}).get("tag_mapping") or {}
    return [str(tag) for tag in (mapping.get("idx_to_tag") or {}).values()]
