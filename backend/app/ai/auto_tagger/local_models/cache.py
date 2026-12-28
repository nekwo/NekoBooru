"""HuggingFace cache lookup: where each model's files live and whether they are downloaded."""
from __future__ import annotations

import json
import logging
import os
from importlib.util import find_spec
from pathlib import Path

from ....core import settings
from ..registry import MODEL_REGISTRY, QWEN_GGUF_MMPROJ_FILE

logger = logging.getLogger(__package__)

# Plain downloads, not hf-xet's: those cannot be cancelled, and huggingface_hub 1.33 and
# later keep their files in a folder all models share, where deleting a model leaves them.
# The hub reads this when it is first imported, which only happens inside functions.
os.environ["HF_HUB_DISABLE_XET"] = "1"


def qwen_gguf_dir(model_id: str) -> Path:
    return settings.models_dir / "gguf" / model_id


def _file_size(path: Path) -> int:
    try:
        return int(path.stat().st_size)
    except OSError:
        return 0


def _expected_download_total(model_id: str) -> int:
    meta = MODEL_REGISTRY.get(model_id) or {}
    expected = int(meta.get("expectedTotalBytes") or 0)
    if expected:
        return expected
    file_sizes = meta.get("fileSizes") or {}
    required = [str(name) for name in meta.get("requiredFiles") or []]
    return sum(int(file_sizes.get(filename) or 0) for filename in required)


def _download_progress_on_disk(model_id: str) -> tuple[int, int]:
    """Bytes that arrived and bytes expected, from the files: some versions of the hub report no bytes."""
    meta = MODEL_REGISTRY.get(model_id) or {}
    if meta.get("storage") != "local_files":
        return _hub_download_progress(meta), _expected_download_total(model_id)

    root = qwen_gguf_dir(model_id)
    required = [str(name) for name in meta.get("requiredFiles") or []]
    file_sizes = meta.get("fileSizes") or {}
    total = _expected_download_total(model_id)
    downloaded = 0
    missing_expected = 0

    for filename in required:
        expected = int(file_sizes.get(filename) or 0)
        path = root / filename
        if path.exists():
            size = _file_size(path)
            downloaded += min(size, expected) if expected else size
        else:
            missing_expected += expected

    cache_download_dir = root / ".cache" / "huggingface" / "download"
    if missing_expected and cache_download_dir.exists():
        partial = 0
        try:
            for path in cache_download_dir.glob("*.incomplete"):
                partial += _file_size(path)
        except OSError:
            partial = 0
        downloaded += min(partial, missing_expected)

    return downloaded, total


def _hub_download_progress(meta: dict) -> int:
    repo_cache = repo_cache_path(str(meta["repoId"]))
    try:
        # Finished files show up in the pinned revision; older revisions do not count.
        finished = [path for path in (repo_cache / "snapshots" / str(meta["revision"])).rglob("*") if path.is_file()]
        return sum(_file_size(path) for path in [*finished, *(repo_cache / "blobs").glob("*.incomplete")])
    except OSError:
        return 0


def qwen_gguf_paths(model_id: str) -> tuple[Path, Path]:
    meta = MODEL_REGISTRY[model_id]
    root = qwen_gguf_dir(model_id)
    files = [str(name) for name in meta.get("requiredFiles") or []]
    model_file = next((name for name in files if not name.startswith("mmproj-")), "")
    if not model_file:
        raise RuntimeError(f"{meta['name']} is missing a configured GGUF model file")
    model_path = root / model_file
    mmproj_path = root / QWEN_GGUF_MMPROJ_FILE
    missing = [str(path) for path in (model_path, mmproj_path) if not path.exists()]
    if missing:
        raise RuntimeError(f"{meta['name']} is not downloaded: {', '.join(missing)}")
    return model_path, mmproj_path


def repo_cache_path(repo_id: str) -> Path:
    return hf_cache_dir() / f"models--{repo_id.replace('/', '--')}"


def _has_neko_models(hub_dir: Path) -> bool:
    """True if any NekoBooru tagger model is cached under this HF hub dir."""
    try:
        if not hub_dir.exists():
            return False
        for meta in MODEL_REGISTRY.values():
            repo = str(meta.get("repoId", ""))
            if repo and (hub_dir / f"models--{repo.replace('/', '--')}").exists():
                return True
    except OSError:
        return False
    return False


def hf_cache_dir() -> Path:
    """Hugging Face hub cache NekoBooru reads, writes, and detects models in.

    Defaults to the app's models dir. Older NekoBooru versions downloaded to
    the default Hugging Face cache, so after an upgrade the app would otherwise
    look in a fresh empty location and report existing models as missing. To
    avoid orphaning them, fall back to the legacy default cache when the app dir
    has no NekoBooru models and the legacy one does.
    """
    primary = settings.models_dir / "huggingface" / "hub"
    if os.environ.get("NEKO_MODELS_DIR"):
        return primary
    legacy = Path.home() / ".cache" / "huggingface" / "hub"
    try:
        different = legacy.resolve() != primary.resolve()
    except OSError:
        different = True
    if different and not _has_neko_models(primary) and _has_neko_models(legacy):
        return legacy
    return primary


def model_cache_paths(repo_id: str) -> list[Path]:
    hub_root = hf_cache_dir().resolve()
    repo_cache = repo_cache_path(repo_id).resolve()
    paths = [repo_cache]

    # File-level downloads can leave repo-specific blobs or incomplete files next
    # to the snapshot cache. Remove only files referenced by this repo cache.
    refs_root = repo_cache / "refs"
    blobs_root = repo_cache / "blobs"
    snapshots_root = repo_cache / "snapshots"
    for root in (refs_root, blobs_root, snapshots_root):
        if root.exists():
            paths.append(root.resolve())

    for path in list(paths):
        if path != hub_root and hub_root not in path.parents:
            raise RuntimeError("Resolved model cache path is outside the Hugging Face cache")

    seen = set()
    unique = []
    for path in paths:
        key = str(path).lower()
        if key in seen:
            continue
        seen.add(key)
        unique.append(path)
    return unique


def model_cache_status(model_id: str = "wd") -> dict:
    meta = MODEL_REGISTRY.get(model_id)
    if not meta:
        raise ValueError(f"Unknown model: {model_id}")

    if meta.get("storage") == "local_files":
        root = qwen_gguf_dir(model_id)
        files = {}
        for filename in [str(name) for name in meta.get("requiredFiles") or []]:
            path = root / filename
            files[filename] = {"downloaded": path.exists(), "path": str(path) if path.exists() else None}
        return {
            "downloaded": bool(files) and all(row["downloaded"] for row in files.values()),
            "files": files,
        }

    if find_spec("huggingface_hub") is None:
        return {
            "downloaded": False,
            "files": {},
        }
    found = [_files_in(folder, meta) for folder in _snapshot_dirs(str(meta["repoId"]), str(meta["revision"]))]
    return next((status for status in found if status["downloaded"]), found[0] if found else _files_in(None, meta))


def model_folder(model_id: str) -> Path:
    """The folder transformers loads a downloaded model from."""
    status = model_cache_status(model_id)
    if not status["downloaded"]:
        raise RuntimeError(f"{MODEL_REGISTRY[model_id]['name']} is not downloaded")
    return Path(status["files"]["config.json"]["path"]).parent


def _files_in(snapshot_root: Path | None, meta: dict) -> dict:
    files = {}
    required_files = [str(name) for name in meta.get("requiredFiles") or []]
    required_kinds = [str(name) for name in meta.get("requiredFileKinds") or []]
    if meta.get("allowPatterns"):
        filenames = list(meta["allowPatterns"])
    elif required_files:
        filenames = required_files
    else:
        filenames = _snapshot_file_names(snapshot_root) if snapshot_root else []
    if "weights" in required_kinds:
        required_files = filenames = [*filenames, *_weight_files(snapshot_root)]

    for filename in filenames:
        try:
            if not snapshot_root:
                raise FileNotFoundError(filename)
            path = str(snapshot_root / filename)
            if not Path(path).exists():
                raise FileNotFoundError(path)
            files[filename] = {"downloaded": True, "path": path}
        except Exception:
            files[filename] = {"downloaded": False, "path": None}
    if required_files:
        downloaded = all(files.get(required, {}).get("downloaded") for required in required_files)
    elif required_kinds:
        downloaded = _files_satisfy_required_kinds(files, required_kinds)
    else:
        downloaded = bool(files) and all(meta["downloaded"] for meta in files.values())
    return {
        "downloaded": downloaded,
        "files": files,
    }


def _weight_files(folder: Path | None) -> list[str]:
    """The files transformers needs for the weights: one, or an index and the parts it names."""
    default = "model.safetensors"
    if not folder:
        return [default]
    for name in (default, "pytorch_model.bin"):
        if (folder / name).exists():
            return [name]
        try:
            parts = set(json.loads((folder / f"{name}.index.json").read_text(encoding="utf-8"))["weight_map"].values())
        except (OSError, ValueError, LookupError):
            continue
        return [f"{name}.index.json", *sorted(parts)]
    return [default]


def _files_satisfy_required_kinds(files: dict, required_kinds: list[str]) -> bool:
    downloaded_names = [
        str(name).lower()
        for name, meta in files.items()
        if isinstance(meta, dict) and meta.get("downloaded")
    ]
    for kind in required_kinds:
        if kind == "onnx" and not any(name.endswith(".onnx") for name in downloaded_names):
            return False
        if kind == "tags" and not any(
            name.endswith((".csv", ".json", ".txt")) and any(token in name for token in ("tag", "label", "class"))
            for name in downloaded_names
        ):
            return False
    return bool(downloaded_names)


def _snapshot_file_names(snapshot_root: Path) -> list[str]:
    names: list[str] = []
    try:
        iterator = snapshot_root.rglob("*")
        for path in iterator:
            try:
                if path.is_file():
                    names.append(str(path.relative_to(snapshot_root)).replace("\\", "/"))
            except OSError as exc:
                logger.debug("Skipping unreadable model cache path %s: %s", path, exc)
    except OSError as exc:
        logger.warning("Could not scan model cache snapshot %s: %s", snapshot_root, exc)
    return names


def _snapshot_dirs(repo_id: str, revision: str) -> list[Path]:
    """The downloaded revisions of a repo: the pinned one, then what "main" was last, then the others, newest first."""
    repo_cache = repo_cache_path(repo_id)
    try:
        there = {path.name: path for path in (repo_cache / "snapshots").iterdir() if path.is_dir()}
        names = sorted(there, key=lambda name: there[name].stat().st_mtime, reverse=True)
    except OSError:
        return []
    try:
        main = (repo_cache / "refs" / "main").read_text(encoding="utf-8").strip()
    except OSError:
        main = None
    first = [name for name in dict.fromkeys((revision, main)) if name in there]
    return [there[name] for name in [*first, *(name for name in names if name not in first)]]
