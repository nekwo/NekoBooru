"""Which models are ready or loaded, the one-at-a-time load queue, unloading, and deleting a model's files."""
from __future__ import annotations

import json
import logging
import shutil
import threading
import time
import uuid
from importlib.util import find_spec

from ...boorus import gelbooru_credentials
from ...media import check_ffmpeg_available
from .core import AutoTagOptions, SUPPORTED_IMAGE_EXTS, SUPPORTED_VIDEO_EXTS
from .local_models import (
    current_download_job,
    gpu_work_lock,
    llama_cpp_importable,
    model_cache_paths,
    model_cache_status,
    no_download_running,
    onnx_runtime_info,
    qwen_gguf_dir,
    repo_cache_path,
    runtime_available,
    torch_runtime_info,
    transformers_pipeline_available,
)
from .options import huggingface_token, load_options, semantic_model_id
from .registry import MODEL_REGISTRY, ONNX_TAGGER_MODEL_IDS, QWEN_SEMANTIC_MODEL_IDS, WD_MODEL_ID
from .remote_worker import remote_worker_status
from .taggers import tagger_for_model, wd_tagger

logger = logging.getLogger(__package__)
_load_worker: threading.Thread | None = None
_load_job: dict | None = None
_load_lock = threading.Lock()
_load_queue: list[str] = []


def worker_status() -> dict:
    """What a main server shows about this instance when it is that server's worker."""
    return {
        "torch": torch_runtime_info(import_torch=False),
        "onnx": {
            **onnx_runtime_info(import_onnx=False),
            **{f"{model_id}Providers": list(tagger_for_model(model_id).providers) for model_id in ONNX_TAGGER_MODEL_IDS},
        },
        "torchDevice": load_options().torchDevice,
        "models": [
            {key: model.get(key) for key in ("id", "name", "downloaded", "loaded", "runtimeAvailable")}
            for model in model_statuses()
        ],
        "ffmpeg": check_ffmpeg_available(),
    }


def status() -> dict:
    model_cache = model_cache_status()
    opts = load_options()
    return {
        "enabled": opts.enabled,
        "model": wd_tagger.name,
        "modelId": WD_MODEL_ID,
        "modelLoaded": wd_tagger.is_loaded(),
        "modelDownloaded": model_cache["downloaded"],
        "modelFiles": model_cache["files"],
        "models": model_statuses(),
        "downloadJob": current_download_job(),
        "loadJob": current_model_load_job(),
        "torch": torch_runtime_info(import_torch=False),
        "onnx": {
            **onnx_runtime_info(import_onnx=False),
            **{f"{model_id}Providers": list(tagger_for_model(model_id).providers) for model_id in ONNX_TAGGER_MODEL_IDS},
        },
        "torchDevice": opts.torchDevice,
        "qwenDevice": _semantic_tagger_for_options(opts).device_info(),
        "semanticModelId": opts.semanticModelId,
        "remote": remote_worker_status(opts),
        "huggingFaceTokenConfigured": bool(huggingface_token()),
        "gelbooruCredentialsConfigured": bool(gelbooru_credentials()),
        "dependencies": {
            "huggingface_hub": find_spec("huggingface_hub") is not None,
            "onnxruntime": find_spec("onnxruntime") is not None,
            "numpy": find_spec("numpy") is not None,
            "pillow": find_spec("PIL") is not None,
            "transformers": find_spec("transformers") is not None,
            "transformers_pipeline": transformers_pipeline_available(),
            "torch": find_spec("torch") is not None,
            "qwen_vl_utils": find_spec("qwen_vl_utils") is not None,
            "llama_cpp": llama_cpp_importable(try_import=False),
        },
        "ffmpeg": check_ffmpeg_available(),
        "supportedImages": sorted(SUPPORTED_IMAGE_EXTS),
        "supportedVideos": sorted(SUPPORTED_VIDEO_EXTS),
        "characterModel": {
            "enabled": opts.characterModelEnabled,
            "model": "Camie Tagger v2",
            "available": model_cache_status("camie")["downloaded"] and find_spec("onnxruntime") is not None,
        },
    }


def current_model_load_job() -> dict | None:
    with _load_lock:
        if not _load_job and not _load_queue:
            return None
        return _load_job_snapshot_locked()


def _semantic_tagger_for_options(opts: AutoTagOptions):
    return tagger_for_model(semantic_model_id(opts))


def start_model_load(model_id: str = "wd") -> dict:
    global _load_job, _load_worker
    tagger = tagger_for_model(model_id)

    with _load_lock:
        if tagger.is_loaded():
            _load_job = _new_load_job(model_id, status="completed", progress=100, message="Model weights already loaded")
            return _load_job_snapshot_locked()
        running = _load_job if _load_job and _load_job.get("status") in {"queued", "running"} else None
        if running and running.get("modelId") == model_id:
            return _load_job_snapshot_locked()
        if model_id in _load_queue:
            return _load_job_snapshot_locked()
        if running:
            # A different model is loading. Queue this one instead of handing
            # back the in-flight job, which used to leave the UI polling a load
            # that was never going to happen.
            _load_queue.append(model_id)
            return _load_job_snapshot_locked()
        _load_queue.append(model_id)
        if _load_worker is None or not _load_worker.is_alive():
            _load_worker = threading.Thread(target=_run_model_load_queue, daemon=True)
            _load_worker.start()
        return _load_job_snapshot_locked()


def _load_job_snapshot_locked() -> dict:
    """Current load job plus anything waiting behind it. Caller holds _load_lock."""
    snapshot = json.loads(json.dumps(_load_job)) if _load_job else {}
    snapshot["queued"] = list(_load_queue)
    return snapshot


def _run_model_load_queue() -> None:
    global _load_job
    while True:
        with _load_lock:
            if not _load_queue:
                return
            model_id = _load_queue.pop(0)
            _load_job = _new_load_job(model_id, status="queued", progress=0, message="Queued model weight load")
            job_id = _load_job["id"]
        _run_model_load_job(job_id, model_id)


def unload_model(model_id: str) -> dict:
    tagger = tagger_for_model(model_id)
    # Freeing weights out from under a running inference crashes the process.
    with gpu_work_lock:
        was_loaded = bool(tagger.unload())
    return {
        "modelId": model_id,
        "model": MODEL_REGISTRY[model_id]["name"],
        "unloaded": was_loaded,
        "loaded": bool(tagger.is_loaded()),
        "models": model_statuses(),
    }


def delete_model_cache(model_id: str) -> dict:
    if model_id not in MODEL_REGISTRY:
        raise ValueError(f"Unknown model: {model_id}")
    with no_download_running():
        pass  # refuse at once, rather than after waiting for the GPU
    # As in unload_model: the weights may be in use.
    with gpu_work_lock:
        was_loaded = bool(tagger_for_model(model_id).unload())
    # That wait can be long, and a download may have started meanwhile.
    with no_download_running():
        cache_path, deleted_paths = _delete_model_files(model_id)
    return {
        "modelId": model_id,
        "model": MODEL_REGISTRY[model_id]["name"],
        "deleted": bool(deleted_paths),
        "unloaded": was_loaded,
        "cachePath": cache_path,
        "deletedPaths": deleted_paths,
        "models": model_statuses(),
    }


def _delete_model_files(model_id: str) -> tuple[str, list[str]]:
    """Where the model was kept, and what was deleted."""
    meta = MODEL_REGISTRY[model_id]
    if meta.get("storage") == "local_files":
        cache_paths = [qwen_gguf_dir(model_id)]
        usual = str(cache_paths[0])
    else:
        cache_paths = model_cache_paths(str(meta["repoId"]))
        usual = str(repo_cache_path(str(meta["repoId"])).resolve())
    deleted_paths = []
    for cache_path in cache_paths:
        if not cache_path.exists():
            continue
        if cache_path.is_dir():
            shutil.rmtree(cache_path)
        else:
            cache_path.unlink()
        deleted_paths.append(str(cache_path))
    return deleted_paths[0] if deleted_paths else usual, deleted_paths


def _new_load_job(model_id: str, *, status: str, progress: int, message: str) -> dict:
    now = time.time()
    estimates = {
        "wd": 20,
        "pixai": 15,
        "camie": 30,
        "cl": 45,
        "haruka": 20,
        "haruka_lite": 20,
        "ocr": 25,
        "whisper": 25,
        "qwen": 90,
        "qwen_gguf_q4": 45,
        "qwen_gguf_q8": 60,
    }
    return {
        "id": str(uuid.uuid4()),
        "modelId": model_id,
        "model": MODEL_REGISTRY[model_id]["name"],
        "repoId": MODEL_REGISTRY[model_id]["repoId"],
        "status": status,
        "stage": status,
        "progress": progress,
        "message": message,
        "estimatedSeconds": estimates.get(model_id, 30),
        "startedAt": now,
        "updatedAt": now,
        "finishedAt": now if status in {"completed", "failed"} else None,
        "error": None,
    }


def _run_model_load_job(job_id: str, model_id: str) -> None:
    def progress(stage: str, percent: int, message: str) -> None:
        with _load_lock:
            if not _load_job or _load_job.get("id") != job_id:
                return
            _load_job["status"] = "running"
            _load_job["stage"] = stage
            _load_job["progress"] = max(0, min(100, int(percent)))
            _load_job["message"] = message
            _load_job["updatedAt"] = time.time()

    try:
        progress("start", 3, "Preparing model runtime")
        # Wait for any in-flight inference: allocating a second model's weights
        # while a tag run is mid-image is how this used to OOM the process.
        if not gpu_work_lock.acquire(blocking=False):
            progress("waiting", 5, "Waiting for the current tagging run to finish")
            gpu_work_lock.acquire()
        try:
            if model_id == "wd":
                wd_tagger.ensure_loaded(progress=progress)
            else:
                progress("load_weights", 15, f"Loading {MODEL_REGISTRY[model_id]['name']} weights into memory")
                if model_id in QWEN_SEMANTIC_MODEL_IDS:
                    tagger_for_model(model_id).ensure_loaded(load_options().torchDevice)
                else:
                    tagger_for_model(model_id).ensure_loaded()
                progress("ready", 100, "Model weights loaded")
        finally:
            gpu_work_lock.release()
        with _load_lock:
            if _load_job and _load_job.get("id") == job_id:
                _load_job["status"] = "completed"
                _load_job["stage"] = "ready"
                _load_job["progress"] = 100
                _load_job["message"] = "Model weights loaded"
                _load_job["finishedAt"] = time.time()
                _load_job["updatedAt"] = time.time()
    except Exception as exc:  # noqa: BLE001
        logger.warning("model load failed for %s: %s", model_id, exc)
        with _load_lock:
            if _load_job and _load_job.get("id") == job_id:
                _load_job["status"] = "failed"
                _load_job["stage"] = "failed"
                _load_job["message"] = "Model load failed"
                _load_job["error"] = str(exc)
                _load_job["finishedAt"] = time.time()
                _load_job["updatedAt"] = time.time()


def model_statuses() -> list[dict]:
    rows = []
    for model_id, meta in MODEL_REGISTRY.items():
        cache = model_cache_status(model_id)
        try:
            loaded = bool(tagger_for_model(model_id).is_loaded())
        except ValueError:
            loaded = False
        rows.append({
            **meta,
            "downloaded": cache["downloaded"],
            "files": cache["files"],
            "runtimeAvailable": runtime_available(model_id, try_import=False),
            "loaded": loaded,
            "providers": _model_runtime_providers(model_id),
        })
    return rows


def _model_runtime_providers(model_id: str) -> list[str]:
    if model_id in ONNX_TAGGER_MODEL_IDS:
        return list(tagger_for_model(model_id).providers)
    if model_id in {"qwen_gguf_q4", "qwen_gguf_q8"} and llama_cpp_importable(try_import=False):
        return ["llama.cpp"]
    return []
