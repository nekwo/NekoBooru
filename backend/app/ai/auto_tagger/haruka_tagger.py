"""Haruka Tagger: EVA02-B/14 at 448 px with a 98,782-tag Danbooru vocabulary (ONNX)."""
from __future__ import annotations

import json
from pathlib import Path

from .cache import model_cache_status
from .core import (
    AutoTagOptions,
    AutoTagResult,
    HARUKA_IMAGE_SIZE,
    HARUKA_METADATA_FILE,
    HARUKA_ONNX_FILE,
)
from .onnx_inputs import (
    _cached_file,
    _flatten_onnx_scores,
    _letterbox,
    _onnx_input_image_size,
    _source_rgb,
)
from .onnx_taggers import OnnxTagger

# rating_g / rating_s / rating_q / rating_e in Haruka's vocabulary.
HARUKA_RATING_NAMES = {"g": "general", "s": "sensitive", "q": "questionable", "e": "explicit"}
# The model card recommends 0.25 for artists; they score lower than other
# categories, so the character threshold alone would hide almost all of them.
HARUKA_ARTIST_THRESHOLD = 0.25


def _haruka_tensor(path: Path, image_size: int):
    """Haruka preprocessing: white letterbox, bicubic, [0,1], ImageNet mean/std, NCHW."""
    import numpy as np  # type: ignore

    arr = np.asarray(_letterbox(_source_rgb(path), image_size), dtype=np.float32) / 255.0
    mean = np.asarray([0.485, 0.456, 0.406], dtype=np.float32)
    std = np.asarray([0.229, 0.224, 0.225], dtype=np.float32)
    arr = (arr - mean) / std
    return np.transpose(arr, (2, 0, 1))[None, ...].astype(np.float32)


def _read_haruka_metadata(path: Path) -> tuple[list[str], list[str], int]:
    """Tag names and categories in output order, plus the input size."""
    with open(path, encoding="utf-8") as fh:
        meta = json.load(fh)
    idx_to_tag = meta.get("idx_to_tag") or {}
    tag_to_category = meta.get("tag_to_category") or {}
    total = int(meta.get("total_tags") or len(idx_to_tag))
    names = [str(idx_to_tag.get(str(idx)) or "") for idx in range(total)]
    # The reference script files a tag missing from the category map as general.
    categories = [str(tag_to_category.get(name) or "general").lower() for name in names]
    return names, categories, int(meta.get("img_size") or HARUKA_IMAGE_SIZE)


class HarukaTagger(OnnxTagger):
    name = "haruka-tagger"

    def _reset(self) -> None:
        self._input_name = "images"
        self._names: list[str] = []
        self._categories: list[str] = []
        self._image_size = HARUKA_IMAGE_SIZE

    def _load(self, progress=None) -> None:
        import onnxruntime as ort  # type: ignore

        files = model_cache_status("haruka").get("files") or {}
        model_path = _cached_file(files, HARUKA_ONNX_FILE)
        metadata_path = _cached_file(files, HARUKA_METADATA_FILE)
        if not model_path or not metadata_path:
            raise RuntimeError("Haruka Tagger model files are not downloaded")

        if progress:
            progress("read_tags", 20, "Reading Haruka Tagger vocabulary")
        self._names, self._categories, image_size = _read_haruka_metadata(Path(metadata_path))
        if not any(self._names):
            raise RuntimeError("Haruka Tagger metadata did not contain any tags")
        if progress:
            progress("load_weights", 40, "Loading Haruka Tagger ONNX weights into memory")
        self._open_session(ort, model_path)
        inputs = self._session.get_inputs()
        self._input_name = inputs[0].name if inputs else "images"
        self._image_size = _onnx_input_image_size(self._session, default=image_size)

    def _vocabulary_rows(self) -> tuple[list[str | None], list[str | None]]:
        return (
            [name or None for name in self._names],
            [category if name else None for name, category in zip(self._names, self._categories)],
        )

    def tag_image(self, path: Path, opts: AutoTagOptions) -> AutoTagResult:
        self.ensure_loaded()
        import numpy as np  # type: ignore

        arr = _haruka_tensor(path, self._image_size)
        outputs = self._session.run(None, {self._input_name: arr})
        logits = _flatten_onnx_scores(outputs, np).astype(np.float64)
        probs = 1.0 / (1.0 + np.exp(-logits))

        # "year" (era_2023_2025 ...) has no limit, so it never passes.
        by_category, display_names = self._tags_by_category(probs, {
            "general": opts.generalThreshold,
            "character": opts.characterThreshold,
            "copyright": opts.characterThreshold,
            "artist": min(opts.characterThreshold, HARUKA_ARTIST_THRESHOLD),
            "rating": 0.01,
        })
        rating = {
            HARUKA_RATING_NAMES.get(tag.removeprefix("rating_"), tag): score for tag, score in by_category["rating"]
        }
        return self._result(
            "haruka", by_category, display_names, rating, opts,
            evidence=(
                ("topTags", "general"), ("topCharacters", "character"), ("topCopyrights", "copyright"),
                ("topArtists", "artist"),
            ),
        )


_haruka_tagger = HarukaTagger()
