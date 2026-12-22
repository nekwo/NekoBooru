"""The ONNX image taggers: what they share, then WD, PixAI, Camie and CL, with their singletons."""
from __future__ import annotations

import csv
import gc
import json
import threading
from pathlib import Path

from PIL import Image

from ..core import AutoTagOptions, AutoTagResult
from ..local_models import create_onnx_session, hf_cache_dir, model_cache_status
from ..options import huggingface_token
from ..registry import (
    CAMIE_METADATA_FILE,
    CL_IMAGE_SIZE,
    CL_MIN_THRESHOLD,
    CL_MODEL_VERSION,
    MODEL_REGISTRY,
    WD_MODEL_ID,
)
from ..sensitivity import safety_from_rating
from .onnx_inputs import (
    _cached_file,
    _cached_file_by_suffix,
    _cached_tag_metadata_file,
    _flatten_onnx_scores,
    _generic_onnx_image_tensor,
    _imagenet_tensor,
    _letterbox,
    _onnx_input_image_size,
    _read_cl_vocabulary,
    _read_pixai_tag_rows,
    _siglip_tensor,
    _source_rgb,
    _TagVocabulary,
)


class OnnxTagger:
    """What the ONNX taggers share: loading once, unloading, and turning scores into a result.

    A tagger declares its vocabulary fields in _reset(), fills them in _load(),
    and says in _vocabulary_rows() which tag and category each score is for.
    """

    name = ""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._loaded = False
        self._clear()

    def _clear(self) -> None:
        self._session = None
        self._vocab: _TagVocabulary | None = None
        self.providers: list[str] = []
        self._reset()

    def _reset(self) -> None:
        raise NotImplementedError

    def _load(self, progress=None) -> None:
        raise NotImplementedError

    def _vocabulary_rows(self) -> tuple[list[str | None], list[str | None]]:
        raise NotImplementedError

    def is_loaded(self) -> bool:
        return self._loaded

    def unload(self) -> bool:
        with self._lock:
            was_loaded = self._loaded
            self._clear()
            self._loaded = False
            gc.collect()
            return was_loaded

    def ensure_loaded(self, progress=None) -> bool:
        with self._lock:
            if self._loaded:
                if progress:
                    progress("ready", 100, "Model weights already loaded")
                return True
            self._load(progress=progress)
            self._vocab = None
            self._vocabulary()
            self._loaded = True
            if progress:
                progress("ready", 100, "Model weights loaded")
            return True

    def _open_session(self, ort, model_path: str) -> None:
        self._session = create_onnx_session(ort, model_path)
        self.providers = list(self._session.get_providers())

    def _vocabulary(self) -> _TagVocabulary:
        if self._vocab is None:
            self._vocab = _TagVocabulary(*self._vocabulary_rows())
        return self._vocab

    def _tags_by_category(
        self, scores, limits: dict[str, float]
    ) -> tuple[dict[str, list[tuple[str, float]]], dict[str, str]]:
        """The tags that reach their category's limit, best first, and their readable spellings.

        Tags of a category without a limit are left out.
        """
        vocab = self._vocabulary()
        by_category: dict[str, list[tuple[str, float]]] = {category: [] for category in limits}
        display_names: dict[str, str] = {}
        # The numpy pass leaves the per-tag Python work to the few dozen tags
        # that can pass; over a 108k vocabulary it used to cost ~0.4 s per image.
        for idx in vocab.passing(scores, limits.get):
            tag = vocab.tags[idx]
            if not tag:
                continue
            if vocab.qualified[idx]:
                display_names[tag] = vocab.qualified[idx]
            by_category[vocab.category(idx)].append((tag, float(scores[idx])))
        for found in by_category.values():
            found.sort(key=lambda item: item[1], reverse=True)
        return by_category, display_names

    def _result(
        self,
        kind: str,
        by_category: dict[str, list[tuple[str, float]]],
        display_names: dict[str, str],
        rating: dict[str, float],
        opts: AutoTagOptions,
        *,
        evidence: tuple[tuple[str, str], ...] = (
            ("topTags", "general"), ("topCharacters", "character"), ("topCopyrights", "copyright"),
        ),
    ) -> AutoTagResult:
        max_tags = max(1, int(opts.maxTags))
        kept = {category: [tag for tag, _ in found[:max_tags]] for category, found in by_category.items()}
        # A tag two categories share goes to the later one.
        categories = {
            tag: category for category in ("general", "character", "copyright", "artist") for tag in kept.get(category, [])
        }
        return AutoTagResult(
            tags=kept["general"],
            character_tags=kept["character"],
            copyright_tags=kept.get("copyright", []),
            rating=rating,
            safety=safety_from_rating(rating, opts) if rating else None,
            categories=categories,
            display_names={tag: raw for tag, raw in display_names.items() if tag in categories},
            evidence={
                "kind": kind,
                **{
                    key: [{"tag": tag, "confidence": score} for tag, score in by_category[category][:10]]
                    for key, category in evidence
                },
                "rating": rating,
            },
            model=self.name,
            enabled=True,
        )


class WdTagger(OnnxTagger):
    name = "wd-eva02-large-tagger-v3"

    def _reset(self) -> None:
        self._tag_rows: list[tuple[str, int]] = []

    def _load(self, progress=None) -> None:
        from huggingface_hub import hf_hub_download  # type: ignore
        import onnxruntime as ort  # type: ignore

        token = huggingface_token()
        if progress:
            progress("resolve_files", 8, "Resolving cached model files")
        # The cache first: without local_files_only every load asked
        # huggingface.co for both files' etags, the bulk of WD's load time.
        # The network is only used when a file is genuinely missing.
        try:
            model_path = hf_hub_download(
                WD_MODEL_ID, "model.onnx", token=token, cache_dir=hf_cache_dir(), local_files_only=True
            )
            tags_path = hf_hub_download(
                WD_MODEL_ID, "selected_tags.csv", token=token, cache_dir=hf_cache_dir(), local_files_only=True
            )
        except Exception:  # noqa: BLE001 - not cached yet: download as before
            model_path = hf_hub_download(WD_MODEL_ID, "model.onnx", token=token, cache_dir=hf_cache_dir())
            if progress:
                progress("resolve_tags", 22, "Resolving tag metadata")
            tags_path = hf_hub_download(WD_MODEL_ID, "selected_tags.csv", token=token, cache_dir=hf_cache_dir())
        if progress:
            progress("load_weights", 35, "Loading ONNX weights into memory")
        self._open_session(ort, model_path)
        if progress:
            progress("read_tags", 85, "Reading tag metadata")
        rows: list[tuple[str, int]] = []
        with open(tags_path, encoding="utf-8") as fh:
            for row in csv.DictReader(fh):
                rows.append((str(row["name"]), int(row["category"])))
        self._tag_rows = rows

    def _vocabulary_rows(self) -> tuple[list[str | None], list[str | None]]:
        # The three categories selected_tags.csv uses.
        categories = {0: "general", 4: "character", 9: "rating"}
        return [name for name, _ in self._tag_rows], [categories.get(category) for _, category in self._tag_rows]

    def tag_image(self, path: Path, opts: AutoTagOptions) -> AutoTagResult:
        self.ensure_loaded()
        import numpy as np  # type: ignore

        image = _letterbox(_source_rgb(path), 448)
        arr = np.asarray(image, dtype=np.float32)[None, ...]

        input_name = self._session.get_inputs()[0].name
        scores = self._session.run(None, {input_name: arr})[0][0]

        by_category, display_names = self._tags_by_category(scores, {
            "general": opts.generalThreshold,
            "character": opts.characterThreshold,
            "rating": float("-inf"),  # every rating is kept
        })
        return self._result(
            "image", by_category, display_names, dict(by_category["rating"]), opts,
            evidence=(("topTags", "general"), ("topCharacters", "character")),
        )


class PixAiTagger(OnnxTagger):
    name = "pixai-tagger-v0.9"

    def _reset(self) -> None:
        self._tag_rows: list[tuple[str, str]] = []
        self._image_size = 448

    def _load(self, progress=None) -> None:
        import onnxruntime as ort  # type: ignore

        cache = model_cache_status("pixai")
        files = cache.get("files") or {}
        model_path = _cached_file_by_suffix(files, ".onnx")
        tags_path = _cached_tag_metadata_file(files)
        if not model_path or not tags_path:
            raise RuntimeError("PixAI model files are not downloaded")

        if progress:
            progress("load_weights", 35, "Loading PixAI ONNX weights into memory")
        self._open_session(ort, model_path)
        self._image_size = _onnx_input_image_size(self._session, default=448)
        if progress:
            progress("read_tags", 85, "Reading PixAI tag metadata")
        self._tag_rows = _read_pixai_tag_rows(Path(tags_path))
        if not self._tag_rows:
            raise RuntimeError("PixAI tag metadata did not contain any tags")

    def _vocabulary_rows(self) -> tuple[list[str | None], list[str | None]]:
        known = {"general", "character", "copyright", "artist", "rating"}
        return (
            [name for name, _ in self._tag_rows],
            [category if category in known else "general" for _, category in self._tag_rows],
        )

    def tag_image(self, path: Path, opts: AutoTagOptions) -> AutoTagResult:
        self.ensure_loaded()
        import numpy as np  # type: ignore

        input_meta = self._session.get_inputs()[0]
        arr = _generic_onnx_image_tensor(path, self._image_size, input_meta.shape)
        outputs = self._session.run(None, {input_meta.name: arr})
        scores = _flatten_onnx_scores(outputs, np)

        by_category, display_names = self._tags_by_category(scores, {
            "general": opts.generalThreshold,
            "character": max(opts.characterThreshold, float(MODEL_REGISTRY["pixai"].get("characterThreshold") or 0.85)),
            "copyright": opts.characterThreshold,
            "artist": opts.characterThreshold,
            "rating": 0.01,
        })
        rating = {tag.replace("rating_", ""): score for tag, score in by_category["rating"][:8]}
        return self._result("pixai", by_category, display_names, rating, opts)


class CamieTagger(OnnxTagger):
    name = "camie-tagger-v2"

    def _reset(self) -> None:
        self._idx_to_tag: dict[str, str] = {}
        self._tag_to_category: dict[str, str] = {}
        self._image_size = 512

    def _load(self, progress=None) -> None:
        import onnxruntime as ort  # type: ignore

        cache = model_cache_status("camie")
        files = cache.get("files") or {}
        model_path = _cached_file(files, "camie-tagger-v2.onnx")
        metadata_path = _cached_file(files, CAMIE_METADATA_FILE)
        if not model_path or not metadata_path:
            raise RuntimeError("Camie model files are not downloaded")

        with open(metadata_path, encoding="utf-8") as fh:
            metadata = json.load(fh)
        info = metadata.get("model_info") or {}
        mapping = ((metadata.get("dataset_info") or {}).get("tag_mapping") or {})
        self._image_size = int(info.get("img_size") or 512)
        self._idx_to_tag = {str(k): str(v) for k, v in (mapping.get("idx_to_tag") or {}).items()}
        self._tag_to_category = {str(k): str(v) for k, v in (mapping.get("tag_to_category") or {}).items()}
        self._open_session(ort, model_path)

    def _vocabulary_rows(self) -> tuple[list[str | None], list[str | None]]:
        size = max((int(key) for key in self._idx_to_tag if key.isdigit()), default=-1) + 1
        names = [self._idx_to_tag.get(str(idx)) for idx in range(size)]
        return names, [self._tag_to_category.get(name, "general") if name else None for name in names]

    def tag_image(self, path: Path, opts: AutoTagOptions) -> AutoTagResult:
        self.ensure_loaded()
        import numpy as np  # type: ignore

        image = _letterbox(_source_rgb(path), self._image_size, fill=(124, 116, 104), resample=Image.LANCZOS)
        arr = _imagenet_tensor(image)
        input_name = self._session.get_inputs()[0].name
        outputs = self._session.run(None, {input_name: arr})
        logits = outputs[1] if len(outputs) >= 2 else outputs[0]
        probs = 1.0 / (1.0 + np.exp(-logits[0]))

        by_category, display_names = self._tags_by_category(probs, {
            "general": opts.generalThreshold,
            "character": opts.characterThreshold,
            "copyright": opts.characterThreshold,
            "artist": opts.characterThreshold,
            "rating": 0.05,
        })
        rating = {tag.replace("rating_", ""): score for tag, score in by_category["rating"][:8]}
        return self._result("camie", by_category, display_names, rating, opts)


class ClTagger(OnnxTagger):
    """CL Tagger v2 (SigLIP2 so400m-patch14-384 + LoRA head, ONNX)."""

    name = "cl-tagger-v2"

    def _reset(self) -> None:
        self._input_name = "pixel_values"
        self._idx_to_tag: dict[int, str] = {}
        self._tag_to_category: dict[str, str] = {}
        self._image_size = CL_IMAGE_SIZE

    def _load(self, progress=None) -> None:
        import onnxruntime as ort  # type: ignore

        cache = model_cache_status("cl")
        files = cache.get("files") or {}
        model_path = _cached_file(files, "model.onnx")
        vocab_path = _cached_file(files, "model_vocabulary.json")
        if not model_path or not vocab_path:
            raise RuntimeError("CL Tagger model files are not downloaded")

        if progress:
            progress("load_weights", 35, "Loading CL Tagger ONNX weights into memory")
        # model.onnx keeps its weights in the sibling model.onnx.data file, which
        # onnxruntime resolves relative to the model path.
        self._open_session(ort, model_path)
        inputs = self._session.get_inputs()
        self._input_name = inputs[0].name if inputs else "pixel_values"
        if len(inputs) > 1:
            raise RuntimeError(
                "This CL Tagger checkpoint expects NaFlex inputs "
                f"({', '.join(item.name for item in inputs)}), which is not supported"
            )
        self._image_size = _onnx_input_image_size(self._session, default=CL_IMAGE_SIZE)
        if progress:
            progress("read_tags", 85, "Reading CL Tagger vocabulary")
        self._idx_to_tag, self._tag_to_category = _read_cl_vocabulary(Path(vocab_path))
        if not self._idx_to_tag:
            raise RuntimeError("CL Tagger vocabulary did not contain any tags")

    def _vocabulary_rows(self) -> tuple[list[str | None], list[str | None]]:
        names = [self._idx_to_tag.get(idx) for idx in range(max(self._idx_to_tag, default=-1) + 1)]
        return names, [self._tag_to_category.get(name) if name else None for name in names]

    def tag_image(self, path: Path, opts: AutoTagOptions) -> AutoTagResult:
        self.ensure_loaded()
        import numpy as np  # type: ignore

        arr = _siglip_tensor(path, self._image_size)
        outputs = self._session.run(None, {self._input_name: arr})
        logits = _flatten_onnx_scores(outputs, np).astype(np.float64)
        probs = 1.0 / (1.0 + np.exp(-logits))

        general_threshold = max(float(opts.generalThreshold), CL_MIN_THRESHOLD)
        character_threshold = max(float(opts.characterThreshold), CL_MIN_THRESHOLD)
        by_category, display_names = self._tags_by_category(probs, {
            "general": general_threshold,
            "character": character_threshold,
            "copyright": character_threshold,
            "rating": 0.01,
        })
        result = self._result("cl", by_category, display_names, dict(by_category["rating"][:8]), opts)
        result.evidence["version"] = CL_MODEL_VERSION
        return result


wd_tagger = WdTagger()
_pixai_tagger = PixAiTagger()
_camie_tagger = CamieTagger()
_cl_tagger = ClTagger()
