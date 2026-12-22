"""Haruka Tagger: EVA02-B/14 at 448 px with a 98,782-tag Danbooru vocabulary (ONNX)."""
from __future__ import annotations

import gc
import json
import threading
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
    _TagVocabulary,
)
from .runtime import _create_onnx_session
from .tag_rules import _camie_safety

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


class HarukaTagger:
    name = "haruka-tagger"

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._loaded = False
        self._session = None
        self._input_name = "images"
        self._names: list[str] = []
        self._categories: list[str] = []
        self._vocab: _TagVocabulary | None = None
        self._image_size = HARUKA_IMAGE_SIZE
        self._providers: list[str] = []

    def is_loaded(self) -> bool:
        return self._loaded

    def unload(self) -> bool:
        with self._lock:
            was_loaded = self._loaded
            self._session = None
            self._names = []
            self._categories = []
            self._vocab = None
            self._providers = []
            self._loaded = False
            gc.collect()
            return was_loaded

    def ensure_loaded(self, progress=None) -> bool:
        with self._lock:
            if self._loaded:
                return True
            self._load(progress=progress)
            self._loaded = True
            return True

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
        self._vocab = _TagVocabulary(
            [name or None for name in self._names],
            [category if name else None for name, category in zip(self._names, self._categories)],
        )
        if progress:
            progress("load_weights", 40, "Loading Haruka Tagger ONNX weights into memory")
        self._session = _create_onnx_session(ort, model_path)
        self._providers = list(self._session.get_providers())
        inputs = self._session.get_inputs()
        self._input_name = inputs[0].name if inputs else "images"
        self._image_size = _onnx_input_image_size(self._session, default=image_size)

    def tag_image(self, path: Path, opts: AutoTagOptions) -> AutoTagResult:
        self.ensure_loaded()
        import numpy as np  # type: ignore

        arr = _haruka_tensor(path, self._image_size)
        outputs = self._session.run(None, {self._input_name: arr})
        logits = _flatten_onnx_scores(outputs, np).astype(np.float64)
        probs = 1.0 / (1.0 + np.exp(-logits))

        thresholds = {
            "general": float(opts.generalThreshold),
            "character": float(opts.characterThreshold),
            "copyright": float(opts.characterThreshold),
            "artist": min(float(opts.characterThreshold), HARUKA_ARTIST_THRESHOLD),
            "rating": 0.01,
        }
        vocab = self._vocab
        display_names: dict[str, str] = {}
        by_category: dict[str, list[tuple[str, float]]] = {key: [] for key in thresholds}
        # "year" (era_2023_2025 ...) has no limit, so it never passes.
        for idx in vocab.passing(probs, thresholds.get):
            tag = vocab.tags[idx]
            if not tag:
                continue
            category = self._categories[idx]
            if vocab.qualified[idx]:
                display_names[tag] = vocab.qualified[idx]
            by_category[category].append((tag, float(probs[idx])))

        for items in by_category.values():
            items.sort(key=lambda item: item[1], reverse=True)

        max_tags = max(1, int(opts.maxTags))
        rating = {
            HARUKA_RATING_NAMES.get(tag.removeprefix("rating_"), tag): score
            for tag, score in by_category["rating"]
        }
        tags = [tag for tag, _ in by_category["general"][:max_tags]]
        character_tags = [tag for tag, _ in by_category["character"][:max_tags]]
        copyright_tags = [tag for tag, _ in by_category["copyright"][:max_tags]]
        artist_tags = [tag for tag, _ in by_category["artist"][:max_tags]]
        categories = {tag: "general" for tag in tags}
        categories.update({tag: "character" for tag in character_tags})
        categories.update({tag: "copyright" for tag in copyright_tags})
        categories.update({tag: "artist" for tag in artist_tags})

        return AutoTagResult(
            tags=tags,
            character_tags=character_tags,
            copyright_tags=copyright_tags,
            rating=rating,
            safety=_camie_safety(rating, opts) if rating else None,
            categories=categories,
            display_names={tag: raw for tag, raw in display_names.items() if tag in categories},
            evidence={
                "kind": "haruka",
                "topTags": [{"tag": n, "confidence": c} for n, c in by_category["general"][:10]],
                "topCharacters": [{"tag": n, "confidence": c} for n, c in by_category["character"][:10]],
                "topCopyrights": [{"tag": n, "confidence": c} for n, c in by_category["copyright"][:10]],
                "topArtists": [{"tag": n, "confidence": c} for n, c in by_category["artist"][:10]],
                "rating": rating,
            },
            model=self.name,
            enabled=True,
        )


_haruka_tagger = HarukaTagger()
