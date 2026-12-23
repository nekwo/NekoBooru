"""tag_media(): which models see a picture or video, and running each one."""
from __future__ import annotations

import logging
import shutil
import time
from pathlib import Path

from ...accounts import without_server_paths
from ...boorus import copyrights_for_characters
from ...core import normalize_tag, qualified_display_name
from ...media import check_ffmpeg_available, get_video_info
from .core import AutoTagOptions, AutoTagResult, SUPPORTED_IMAGE_EXTS, SUPPORTED_VIDEO_EXTS
from .local_models import (
    disable_onnx_cuda,
    gpu_work_lock,
    is_cuda_context_fatal,
    model_cache_status,
    runtime_available,
)
from .options import load_options, semantic_model_id
from .registry import MODEL_REGISTRY, ONNX_TAGGER_MODEL_IDS
from .remote_worker import tag_media_remote
from .results import combine_results, dedupe_plain_strings, merge_frame_results, post_process
from .taggers import (
    add_visual_tag_hints,
    analyze_qwen_image,
    analyze_qwen_video_frames,
    extract_video_frames_at_timestamps,
    frame_timestamps,
    ocr_tagger,
    sample_qwen_video_frames,
    sample_video_frames,
    tagger_for_model,
    wd_tagger,
    whisper_tagger,
)

logger = logging.getLogger(__package__)

# Models already rebuilt on CPU after a CUDA fault, so a tagger that is broken
# for some other reason costs one retry per process rather than one per image.
_ONNX_CPU_REBUILT: set[str] = set()


def tag_media(path: Path, opts: AutoTagOptions | None = None) -> AutoTagResult:
    opts = opts or load_options()
    path = Path(path)
    if not opts.enabled:
        return AutoTagResult(enabled=False, error="disabled")
    if opts.remoteEnabled and opts.remoteUrl:
        # Remote work happens on the worker's GPU, so it must not queue behind
        # the local lock.
        return tag_media_remote(path, opts)
    return infer_local(path, opts)


def infer_local(path: Path, opts: AutoTagOptions) -> AutoTagResult:
    """Run the model pipeline in this process (the worker side / local mode).

    Holds the GPU lock here rather than in tag_media() so the worker's /infer
    endpoint is covered too — several callers hitting a worker at once would
    otherwise run concurrent inference and exhaust VRAM.
    """
    path = Path(path)
    with gpu_work_lock:
        result = _infer_local_locked(path, opts)
    # Outside the lock on purpose: this is network I/O, and holding the GPU
    # while waiting on a booru would stall every other tagging request.
    if opts.booruLookupEnabled:
        _add_booru_copyrights(result, opts)
    return result


def _add_booru_copyrights(result: AutoTagResult, opts: AutoTagOptions) -> None:
    """Add series tags for recognised characters. Purely additive.

    Never removes or reorders what the model produced, and never raises: a slow
    or unreachable booru degrades to the model's own output.
    """
    if not result.character_tags:
        return
    try:
        found = copyrights_for_characters(
            result.character_tags,
            display_names=result.display_names,
        )
    except Exception as exc:  # noqa: BLE001
        logger.debug("booru copyright lookup failed: %s", exc)
        return

    existing = {normalize_tag(tag) for tag in result.copyright_tags}
    added: list[str] = []
    for character, copyright_name in found.items():
        tag = normalize_tag(copyright_name)
        if not tag or tag in existing:
            continue
        existing.add(tag)
        added.append(tag)
        result.copyright_tags.append(tag)
        result.categories[tag] = "copyright"
        qualified = qualified_display_name(copyright_name)
        if qualified:
            result.display_names.setdefault(tag, qualified)
        logger.info("booru lookup added copyright %s for character %s", tag, character)
    if added and isinstance(result.evidence, dict):
        result.evidence["booruCopyrights"] = added


def _infer_local_locked(path: Path, opts: AutoTagOptions) -> AutoTagResult:
    try:
        if path.suffix.lower() in SUPPORTED_IMAGE_EXTS:
            if not opts.tagImages:
                return AutoTagResult(enabled=True, error="images_disabled")
            return post_process(_tag_image(path, opts), path, opts)
        if path.suffix.lower() in SUPPORTED_VIDEO_EXTS:
            if not opts.tagVideos:
                return AutoTagResult(enabled=True, error="videos_disabled")
            return post_process(_tag_video_with_enrichers(path, opts), path, opts)
        return AutoTagResult(enabled=True, error="unsupported_media_type")
    except ImportError as exc:
        logger.warning("auto tagger dependencies are missing: %s", exc)
        return AutoTagResult(enabled=True, model=wd_tagger.name, error="missing_dependencies")
    except Exception as exc:  # noqa: BLE001
        logger.warning("auto tagger failed for %s: %s", path, exc)
        return AutoTagResult(enabled=True, model=wd_tagger.name, error=without_server_paths(str(exc)))


def _tag_image(path: Path, opts: AutoTagOptions) -> AutoTagResult:
    results: list[AutoTagResult] = []
    context: dict = {}
    if opts.wdEnabled:
        wd = _unavailable_model_result("wd") or _run_optional("wd", lambda: wd_tagger.tag_image(path, opts))
        results.append(wd)
        add_visual_tag_hints(context, [wd])
    results.extend(_optional_image_results(path, opts, context=context))
    if not results:
        return AutoTagResult(enabled=True, error="no_models_enabled")
    return combine_results(results)


def _enabled_image_enrichers(opts: AutoTagOptions) -> list[str]:
    """The ONNX taggers that run beside WD, which videos sample frames for on its own."""
    return [
        model_id
        for model_id in ONNX_TAGGER_MODEL_IDS
        if model_id != "wd" and getattr(opts, MODEL_REGISTRY[model_id]["settingKey"])
    ]


def _optional_image_results(
    path: Path,
    opts: AutoTagOptions,
    context: dict | None = None,
    *,
    include_qwen: bool = True,
) -> list[AutoTagResult]:
    results: list[AutoTagResult] = []
    for model_id in _enabled_image_enrichers(opts):
        tagger = tagger_for_model(model_id)
        tagged = _unavailable_model_result(model_id) or _run_optional(model_id, lambda: tagger.tag_image(path, opts))
        results.append(tagged)
        add_visual_tag_hints(context, [tagged])
    if opts.ocrEnabled:
        ocr = _unavailable_model_result("ocr") or _run_optional("ocr", lambda: ocr_tagger.read_image(path))
        results.append(ocr)
        if context is not None and ocr.evidence.get("text"):
            context["ocrText"] = ocr.evidence.get("text")
    if include_qwen and (opts.qwenEnabled or opts.semanticPoliticalEnabled):
        model_id = semantic_model_id(opts)
        tagger = tagger_for_model(model_id)
        results.append(
            _unavailable_model_result(model_id)
            or _run_optional(model_id, lambda: analyze_qwen_image(tagger, path, context=context, opts=opts))
        )
    return results


def _tag_video_with_enrichers(path: Path, opts: AutoTagOptions) -> AutoTagResult:
    base = _run_optional("wd", lambda: _tag_video(path, opts)) if opts.wdEnabled else _tag_video(path, opts)
    results = [base]
    context: dict = {"mediaType": "video"}
    add_visual_tag_hints(context, [base])
    if opts.whisperEnabled:
        whisper = _unavailable_model_result("whisper") or _run_optional("whisper", lambda: whisper_tagger.transcribe_video(path, opts))
        results.append(whisper)
        if whisper.evidence.get("transcript"):
            context["transcript"] = whisper.evidence.get("transcript")
    visual_enrichers = bool(_enabled_image_enrichers(opts)) or opts.ocrEnabled
    qwen_enricher = opts.qwenEnabled or opts.semanticPoliticalEnabled
    if visual_enrichers:
        frames = sample_video_frames(path, opts, frame_count=opts.videoMaxFrames, prefix="visual-frames-")
        if frames:
            try:
                visual_result = _tag_video_frames_with_image_enrichers(frames, opts, context=context)
                results.append(visual_result)
                add_visual_tag_hints(context, [visual_result])
            finally:
                shutil.rmtree(frames[0][1].parent, ignore_errors=True)
    if qwen_enricher:
        model_id = semantic_model_id(opts)
        tagger = tagger_for_model(model_id)
        unavailable = _unavailable_model_result(model_id)
        if unavailable:
            results.append(unavailable)
        elif opts.qwenVideoUseFps and hasattr(tagger, "analyze_video"):
            results.append(_run_optional(model_id, lambda: tagger.analyze_video(path, context=context, opts=opts)))
        else:
            frames, qwen_mode = sample_qwen_video_frames(path, opts)
            if frames:
                try:
                    results.append(_run_optional(model_id, lambda: analyze_qwen_video_frames(tagger, frames, context=context, opts=opts, mode=qwen_mode)))
                finally:
                    shutil.rmtree(frames[0][1].parent, ignore_errors=True)
            else:
                results.append(AutoTagResult(enabled=True, model=str(MODEL_REGISTRY[model_id]["name"]), error="no_video_frames"))
    return combine_results(results)


def _run_optional(model_id: str, fn) -> AutoTagResult:
    started = time.perf_counter()
    try:
        return _set_result_duration(fn(), started)
    except ImportError as exc:
        error = f"missing_runtime_dependency: {without_server_paths(str(exc))}"
        return AutoTagResult(
            enabled=True,
            model=str(MODEL_REGISTRY[model_id]["name"]),
            error=error,
            evidence={"kind": model_id, "error": error},
            duration_ms=_elapsed_ms(started),
        )
    except Exception as exc:  # noqa: BLE001
        if is_cuda_context_fatal(exc):
            disable_onnx_cuda(f"{model_id}: {exc}")
            recovered = _retry_optional_on_cpu(model_id, fn, started)
            if recovered is not None:
                return recovered
        logger.warning("%s pipeline failed: %s", model_id, exc)
        error = without_server_paths(str(exc))  # models name the file they could not read
        return AutoTagResult(
            enabled=True,
            model=str(MODEL_REGISTRY[model_id]["name"]),
            error=error,
            evidence={"kind": model_id, "error": error},
            duration_ms=_elapsed_ms(started),
        )


def _retry_optional_on_cpu(model_id: str, fn, started: float) -> AutoTagResult | None:
    """Rebuild an ONNX tagger on CPU after a fatal CUDA fault and run it once more."""
    if model_id not in ONNX_TAGGER_MODEL_IDS or model_id in _ONNX_CPU_REBUILT:
        return None
    _ONNX_CPU_REBUILT.add(model_id)
    try:
        tagger_for_model(model_id).unload()
    except Exception as exc:  # noqa: BLE001
        logger.debug("Could not unload %s before the CPU retry: %s", model_id, exc)
        return None
    try:
        result = _set_result_duration(fn(), started)
    except Exception as exc:  # noqa: BLE001
        logger.warning("%s pipeline failed after falling back to CPU: %s", model_id, exc)
        return None
    logger.info("%s recovered on CPU after the CUDA context faulted", model_id)
    return result


def _set_result_duration(result: AutoTagResult, started: float) -> AutoTagResult:
    result.duration_ms = _elapsed_ms(started)
    if isinstance(result.evidence, dict):
        result.evidence.setdefault("durationMs", result.duration_ms)
    return result


def _elapsed_ms(started: float) -> int:
    return max(0, int(round((time.perf_counter() - started) * 1000)))


def _unavailable_model_result(model_id: str) -> AutoTagResult | None:
    meta = MODEL_REGISTRY[model_id]
    model_name = str(meta["name"])
    if not runtime_available(model_id):
        message = "missing_runtime_dependency"
    elif not model_cache_status(model_id).get("downloaded"):
        message = "model_not_downloaded"
    else:
        return None
    return AutoTagResult(
        enabled=True,
        model=model_name,
        error=message,
        evidence={
            "kind": model_id,
            "error": message,
            "repoId": meta["repoId"],
            "action": "download_model" if message == "model_not_downloaded" else "install_ai_runtime",
        },
    )


def _tag_video_frames_with_image_enrichers(
    frames: list[tuple[float, Path]],
    opts: AutoTagOptions,
    context: dict | None = None,
) -> AutoTagResult:
    frame_results: list[tuple[float, AutoTagResult]] = []
    for ts, frame in frames:
        result = combine_results(_optional_image_results(frame, opts, context=context, include_qwen=False))
        if result.all_tags or result.rating or result.error:
            frame_results.append((ts, result))
    if not frame_results:
        return AutoTagResult(enabled=True, model="frame-enrichers", error="no_video_frames")
    merged = merge_frame_results(frame_results, opts)
    merged.model = "+".join(dedupe_plain_strings([result.model for _, result in frame_results if result.model])) or "frame-enrichers"
    if isinstance(merged.evidence, dict):
        merged.evidence["kind"] = "video_frame_enrichers"
    return merged


def _tag_video(path: Path, opts: AutoTagOptions) -> AutoTagResult:
    if not opts.wdEnabled:
        return AutoTagResult(enabled=True, model=wd_tagger.name)
    unavailable = _unavailable_model_result("wd")
    if unavailable:
        return unavailable
    if not check_ffmpeg_available():
        return AutoTagResult(enabled=True, model=wd_tagger.name, error="ffmpeg_missing")

    duration = get_video_info(path)["duration"]
    if duration and duration > opts.videoMaxDurationSeconds:
        duration = float(opts.videoMaxDurationSeconds)
    timestamps = frame_timestamps(duration, opts)
    if not timestamps:
        return AutoTagResult(enabled=True, model=wd_tagger.name, error="video_duration_unknown")

    frames = extract_video_frames_at_timestamps(path, timestamps, prefix="frames-")
    if not frames:
        return AutoTagResult(enabled=True, model=wd_tagger.name, error="no_video_frames")
    try:
        merged = merge_frame_results([(ts, wd_tagger.tag_image(frame, opts)) for ts, frame in frames], opts)
        merged.model = wd_tagger.name
        return merged
    finally:
        shutil.rmtree(frames[0][1].parent, ignore_errors=True)
