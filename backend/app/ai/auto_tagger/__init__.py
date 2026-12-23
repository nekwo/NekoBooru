"""Optional local image/video auto-tagging: one file in, its tags and rating out.

Parts, lowest first; each imports only from the ones above it, and the two
folders are entered through their own door:
  core          The settings a run takes and the result it gives.
  registry      Which models exist, and what the Settings page and extension show about them.
  sensitivity   Safe, sketchy or unsafe: how a model's scores or words become a rating.
  results       Merging models and video frames, excluded tags, merging into a post.
  options       Loading, saving and checking the settings, plus the stored tokens.
  local_models/ What this machine can run, which model files are here, downloading them.
  taggers/      The taggers themselves, one class per model.
  remote_worker Tagging on another NekoBooru instead of here.
  loading       Status, the load queue, unloading, deleting a model.
  dispatch      tag_media(): which models see a file, and running each one.

A part looks up what it imported in its own globals, so a test that redirects
a call patches the part that makes it (``auto_tagger.dispatch.runtime_available``).
"""
from .core import AutoTagOptions, AutoTagResult, DEFAULT_SEMANTIC_PROMPT, SUPPORTED_IMAGE_EXTS, SUPPORTED_VIDEO_EXTS
from .registry import (
    MIRRORED_MODEL_FLAGS,
    MODEL_FLAGS,
    MODEL_FLAG_KEYS,
    MODEL_REGISTRY,
    ONNX_TAGGER_MODEL_IDS,
    QWEN_SEMANTIC_MODEL_IDS,
    model_registry_payload,
)
from .sensitivity import normalize_safety_label, promote_safety
from .results import merge_with_existing
from .options import (
    delete_huggingface_token,
    delete_tagger_worker_token,
    load_options,
    options_for_request,
    save_huggingface_token,
    save_options,
    save_tagger_worker_token,
    semantic_model_id,
    tagger_worker_token,
    validate_options,
)
from .local_models import (
    cancel_model_download,
    current_download_job,
    download_all_model_ids,
    model_cache_status,
    runtime_available,
    start_model_download,
)
from .taggers import vocabulary_tags
from .remote_worker import remote_worker_status, result_to_json, wait_for_own_worker
from .loading import (
    current_model_load_job,
    delete_model_cache,
    model_statuses,
    start_model_load,
    status,
    unload_model,
    worker_status,
)
from .dispatch import infer_local, tag_media

__all__ = [
    "AutoTagOptions",
    "AutoTagResult",
    "DEFAULT_SEMANTIC_PROMPT",
    "MIRRORED_MODEL_FLAGS",
    "MODEL_FLAGS",
    "MODEL_FLAG_KEYS",
    "MODEL_REGISTRY",
    "ONNX_TAGGER_MODEL_IDS",
    "QWEN_SEMANTIC_MODEL_IDS",
    "SUPPORTED_IMAGE_EXTS",
    "SUPPORTED_VIDEO_EXTS",
    "cancel_model_download",
    "current_download_job",
    "current_model_load_job",
    "delete_huggingface_token",
    "delete_model_cache",
    "delete_tagger_worker_token",
    "download_all_model_ids",
    "infer_local",
    "load_options",
    "merge_with_existing",
    "model_cache_status",
    "model_registry_payload",
    "model_statuses",
    "normalize_safety_label",
    "options_for_request",
    "promote_safety",
    "remote_worker_status",
    "result_to_json",
    "runtime_available",
    "save_huggingface_token",
    "save_options",
    "save_tagger_worker_token",
    "semantic_model_id",
    "start_model_download",
    "start_model_load",
    "status",
    "tag_media",
    "tagger_worker_token",
    "unload_model",
    "validate_options",
    "vocabulary_tags",
    "wait_for_own_worker",
    "worker_status",
]
