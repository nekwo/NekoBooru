"""Bulk tagging jobs: which posts and models one covers, the queue, and applying its suggestions."""
from __future__ import annotations

import asyncio
import json
import logging
from dataclasses import dataclass
from datetime import datetime

from sqlalchemy import Select, case, desc, func, select, update

from ..accounts import USE_AI, may_still, rights_now
from ..core import DiskFull, async_session, backup_before_job, unexpected
from ..models import AutoTagJob, AutoTagSuggestion, Post, PostTag
from .adding import add_to_post, hold_writes, tag_names, what_is_new
from .analysis import save_analysis_from_result
from .auto_tagger import (
    MODEL_REGISTRY,
    QWEN_SEMANTIC_MODEL_IDS,
    SUPPORTED_IMAGE_EXTS,
    SUPPORTED_VIDEO_EXTS,
    AutoTagOptions,
    load_options,
    merge_with_existing,
    model_cache_status,
    options_for_request,
    remote_worker_status,
    runtime_available,
    semantic_model_id,
    validate_options,
)
from .post_tagging import tag_post
from .similar_tags import merge_similar_post_tags

logger = logging.getLogger(__name__)


@dataclass
class _QueuedJob:
    job_id: int
    owner_id: int
    post_ids: list[int]


# Jobs run one at a time, whoever started them: they share one GPU. An account
# has at most one unfinished job, so no account can keep the others waiting for
# more than that. The queue lives in this process; a restart ends what is in it.
_waiting: list[_QueuedJob] = []
_running: _QueuedJob | None = None
_worker: asyncio.Task | None = None
# Accounts whose job create_job is still preparing.
_preparing: set[int] = set()

UNFINISHED_STATUSES = ("queued", "running", "cancelling")
# A job whose first posts all fail is misconfigured, not unlucky; stop it
# rather than grind through the whole library writing nothing.
EARLY_FAILURE_LIMIT = 10
# Results that mean "not this post's kind of media", not a model failure.
_SKIP_ERRORS = {"images_disabled", "videos_disabled", "unsupported_media_type"}
# Target mode: the whole library through every model that can run.
EVERYTHING_MODE = "everything"


class NoModelOutput(RuntimeError):
    """Every model the job asked for failed or could not run on this post."""


def _live_jobs() -> list[_QueuedJob]:
    return [*_waiting, *([_running] if _running else [])]


def _has_unfinished_job(owner_id: int) -> bool:
    return owner_id in _preparing or any(job.owner_id == owner_id for job in _live_jobs())


async def close_interrupted_jobs() -> None:
    """End the jobs a restart or crash left unfinished.

    Jobs only wait and run in this process, so an unfinished row that is not
    among them has nothing left to finish it.
    """
    async with async_session() as db:
        unfinished = list(
            (await db.execute(select(AutoTagJob.id).where(AutoTagJob.status.in_(UNFINISHED_STATUSES)))).scalars()
        )
        # Checked after reading the rows: a job created later is not among them,
        # and one that ended meanwhile no longer matches the update. A job being
        # prepared may have its row already, so then this waits for the next call.
        abandoned = set(unfinished) - {job.job_id for job in _live_jobs()}
        if not abandoned or _preparing:
            return
        await db.execute(
            update(AutoTagJob)
            .where(AutoTagJob.id.in_(abandoned), AutoTagJob.status.in_(UNFINISHED_STATUSES))
            .values(
                status=case((AutoTagJob.cancel_requested.is_(True), "cancelled"), else_="failed"),
                error=case(
                    (AutoTagJob.cancel_requested.is_(True), AutoTagJob.error),
                    else_="Interrupted: NekoBooru stopped before this job finished. Start it again to continue.",
                ),
                finished_at=datetime.utcnow(),
            )
        )
        await db.commit()


async def current_job(owner_id: int) -> AutoTagJob | None:
    """The account's waiting or running job."""
    await close_interrupted_jobs()
    async with async_session() as db:
        result = await db.execute(
            select(AutoTagJob)
            .where(AutoTagJob.owner_id == owner_id, AutoTagJob.status.in_(UNFINISHED_STATUSES))
            .order_by(desc(AutoTagJob.created_at))
            .limit(1)
        )
        return result.scalars().first()


async def get_job(job_id: int) -> AutoTagJob | None:
    await close_interrupted_jobs()
    async with async_session() as db:
        return await db.get(AutoTagJob, job_id)


def _model_unready(model_id: str) -> str | None:
    """Why a model cannot run in this process, or None when it can."""
    if not runtime_available(model_id):
        return "missing_runtime_dependency"
    if not model_cache_status(model_id).get("downloaded"):
        return "model_not_downloaded"
    return None


def _enabled_models(opts: AutoTagOptions) -> list[str]:
    # The three Qwen ids share qwenEnabled; semanticModelId picks the one that runs.
    semantic = semantic_model_id(opts)
    out = []
    for model_id, meta in MODEL_REGISTRY.items():
        key = meta.get("settingKey")
        if not key or not getattr(opts, key, False):
            continue
        if model_id in QWEN_SEMANTIC_MODEL_IDS and model_id != semantic:
            continue
        out.append(model_id)
    return out


def everything_overrides(opts: AutoTagOptions) -> dict:
    """Option overrides for the "everything" target: every post, every model
    that can run here, ratings applied, similar posts' tags inherited, and the
    semantic analysis saved. Tags are still only ever added (adding.py), so
    nothing is removed or doubled."""
    overrides = {
        "enabled": True,
        "tagImages": True,
        "tagVideos": True,
        "applySafety": True,
        "inheritSimilarTags": True,
        "saveSemanticAnalysis": True,
    }
    remote = bool(opts.remoteEnabled and opts.remoteUrl)
    for model_id, meta in MODEL_REGISTRY.items():
        key = meta.get("settingKey")
        if key and model_id not in QWEN_SEMANTIC_MODEL_IDS and (remote or _model_unready(model_id) is None):
            overrides[key] = True
    # One Qwen backend runs: the selected one if it is ready, else any that is.
    preferred = semantic_model_id(opts)
    qwen_ready = [preferred] if remote else [
        model_id
        for model_id in (preferred, *sorted(QWEN_SEMANTIC_MODEL_IDS - {preferred}))
        if _model_unready(model_id) is None
    ]
    if qwen_ready:
        overrides.update(qwenEnabled=True, semanticPoliticalEnabled=True, semanticModelId=qwen_ready[0])
    return overrides


def preflight_error(opts: AutoTagOptions) -> str | None:
    """Refuse a job none of whose models can run, instead of letting it skate
    through the library adding only media-type and provenance tags."""
    if not opts.enabled:
        return "Auto-tagging is turned off. Enable it in the AI settings first."
    if opts.remoteEnabled and opts.remoteUrl:
        return None  # nothing_can_run() asks the worker
    models = _enabled_models(opts)
    if not models:
        return "No models are enabled. Enable at least one model in the Model Registry."
    problems = {model_id: _model_unready(model_id) for model_id in models}
    if all(problems.values()):
        detail = ", ".join(f"{MODEL_REGISTRY[m]['name']} ({why})" for m, why in problems.items())
        return f"None of the enabled models can run here: {detail}. Install the AI runtime and download a model first."
    return None


def nothing_can_run(opts: AutoTagOptions) -> str | None:
    """Why no post at all can be tagged just now, though the settings ask for it. Asks the worker, if there is one."""
    enabled = _enabled_models(opts)
    if not opts.enabled or not enabled:
        return None  # what an admin chose does not pass by itself
    if not (opts.remoteEnabled and opts.remoteUrl):
        return preflight_error(opts)
    remote = remote_worker_status(opts)
    if remote["reachable"]:
        models = remote["worker"]["models"] or []
        ready = {model.get("id") for model in models if model.get("downloaded") and model.get("runtimeAvailable")}
        return None if not models or ready & set(enabled) else "The AI worker has none of the enabled models ready."
    if remote["error"] == "worker_error_404":
        return None  # a worker from before it could be asked
    if remote["error"] == "worker_starting":
        return "The AI worker is still starting."
    return "The AI worker refuses this server's token." if remote["error"] == "worker_error_401" else "The AI worker does not answer."


def no_model_output(result) -> bool:
    # combine_results only sets error when no model produced a tag, so an
    # error with no rating or safety verdict means nothing actually ran.
    return bool(result.error) and result.error not in _SKIP_ERRORS and not result.rating and not result.safety


async def create_job(
    *,
    mode: str,
    dry_run: bool = True,
    post_ids: list[int] | None = None,
    overrides: dict | None = None,
    owner_id: int,
) -> AutoTagJob:
    global _worker
    if _has_unfinished_job(owner_id):
        raise RuntimeError("You already have a tagging job waiting or running")
    _preparing.add(owner_id)
    try:
        job, candidates = await _prepare_job(
            mode=mode, dry_run=dry_run, post_ids=post_ids, overrides=overrides, owner_id=owner_id
        )
        _waiting.append(_QueuedJob(job.id, owner_id, candidates))
        if _worker is None or _worker.done():
            _worker = asyncio.create_task(_run_waiting_jobs())
    finally:
        _preparing.discard(owner_id)
    return job


async def _run_waiting_jobs() -> None:
    global _running
    try:
        while _waiting:
            _running = _waiting.pop(0)
            try:
                await run_job(_running.job_id, _running.post_ids)
            except Exception:  # noqa: BLE001 - its row is closed as interrupted; the next job still runs
                logger.exception("auto-tag job %s stopped unexpectedly", _running.job_id)
    finally:
        _running = None
        # Only a shutdown ends this with jobs left; they cannot outlive it.
        _waiting.clear()


async def _prepare_job(
    *, mode: str, dry_run: bool, post_ids: list[int] | None, overrides: dict | None, owner_id: int
) -> tuple[AutoTagJob, list[int]]:
    opts = options_for_request(overrides)
    if mode == EVERYTHING_MODE:
        opts = validate_options({**opts.__dict__, **everything_overrides(opts)})
    problem = preflight_error(opts)
    if problem:
        raise RuntimeError(problem)
    async with async_session() as db:
        candidates = await candidate_post_ids(db, mode=mode, opts=opts, post_ids=post_ids, owner_id=owner_id)
        job = AutoTagJob(
            owner_id=owner_id,
            status="queued",
            mode=mode,
            dry_run=dry_run,
            total=len(candidates),
            settings_snapshot=json.dumps(opts.__dict__),
        )
        db.add(job)
        await db.commit()
        await db.refresh(job)
        return job, candidates


async def _copy_database(label: str) -> None:
    try:
        await backup_before_job(label)
    except DiskFull as exc:
        raise RuntimeError(f"No post was tagged, because the database could not be copied first. {exc}") from exc
    except Exception as exc:  # noqa: BLE001
        raise RuntimeError(unexpected("Copying the database before tagging", exc)) from exc


async def candidate_post_ids(
    db, *, mode: str, opts: AutoTagOptions, post_ids: list[int] | None = None, owner_id: int
) -> list[int]:
    # Bulk jobs only ever touch what the initiating user may change: accounts
    # share the queue, not the content it processes. Posts of the server library
    # are among that only when they were picked by hand.
    if mode == "selected":
        return await changeable_among(db, owner_id, post_ids or [])
    return list(await db.scalars(_candidates(mode, opts, owner_id).order_by(Post.id)))


def _candidates(mode: str, opts: AutoTagOptions, owner_id: int) -> Select:
    """The ids of the posts a job of this mode covers."""
    stmt = select(Post.id).where(Post.deleted_at.is_(None), Post.owner_id == owner_id)
    if mode == "images":
        stmt = stmt.where(Post.extension.in_(SUPPORTED_IMAGE_EXTS))
    elif mode == "videos":
        stmt = stmt.where(Post.extension.in_(SUPPORTED_VIDEO_EXTS))
    elif mode == "untagged":
        stmt = stmt.outerjoin(PostTag, PostTag.c.post_id == Post.id).group_by(Post.id).having(func.count(PostTag.c.tag_id) == 0)
    elif mode not in {"all", EVERYTHING_MODE}:  # "lightly_tagged", and any mode not known here
        stmt = (
            stmt.outerjoin(PostTag, PostTag.c.post_id == Post.id)
            .group_by(Post.id)
            .having(func.count(PostTag.c.tag_id) <= opts.lightlyTaggedMaxTags)
        )
    return stmt


async def changeable_among(db, user_id: int, post_ids: list[int]) -> list[int]:
    """Those of these posts the user may change now: a job may wait for long."""
    # As one value: SQLite limits how many a statement may have.
    these = select(func.json_each(json.dumps(post_ids)).table_valued("value").c.value)
    rows = await db.scalars(
        select(Post.id)
        .where(Post.id.in_(these), Post.deleted_at.is_(None), (await rights_now(db, user_id)).posts)
        .order_by(Post.id)
    )
    return list(rows)


async def estimate(mode: str, owner_id: int) -> dict:
    opts = load_options()
    counts: dict = {"total": 0, "images": 0, "videos": 0, "gifs": 0}
    if mode == EVERYTHING_MODE:
        # Name what "every model" means on this install before the job starts.
        everything = validate_options({**opts.__dict__, **everything_overrides(opts)})
        remote = bool(everything.remoteEnabled and everything.remoteUrl)
        counts["models"] = [
            str(MODEL_REGISTRY[m]["name"])
            for m in _enabled_models(everything)
            if remote or _model_unready(m) is None
        ]
    async with async_session() as db:
        rows = await db.execute(
            select(Post.extension, func.count())
            .where(Post.id.in_(_candidates(mode, opts, owner_id)))
            .group_by(Post.extension)
        )
        for ext, count in rows.all():
            kind = "gifs" if ext == ".gif" else "videos" if ext in SUPPORTED_VIDEO_EXTS else "images"
            counts[kind] += count
            counts["total"] += count
        return counts


async def run_job(job_id: int, candidates: list[int]) -> None:
    async with async_session() as db:
        job = await db.get(AutoTagJob, job_id)
        if not job:
            return
        job.status = "running"
        job.started_at = datetime.utcnow()
        await db.commit()
        # A job that is no dry run changes tags and ratings on every candidate. The copy lets a bad
        # run be undone; made only now, so that this undoes nothing done while the job waited.
        if not job.dry_run and candidates:
            try:
                await _copy_database(f"pre-autotag-{job.mode}")
            except RuntimeError as exc:
                job.status = "failed"
                job.error = str(exc)
                job.finished_at = datetime.utcnow()
                await db.commit()
                return

    for post_id in candidates:
        async with async_session() as db:
            job = await db.get(AutoTagJob, job_id)
            if not job or job.cancel_requested or job.status == "cancelling":
                if job:
                    job.status = "cancelled"
                    job.finished_at = datetime.utcnow()
                    await db.commit()
                return
            if not await may_still(job.owner_id, USE_AI):
                job.status = "failed"
                job.error = "An admin no longer allows this account to use the AI."
                job.finished_at = datetime.utcnow()
                await db.commit()
                return
            opts = validate_options(json.loads(job.settings_snapshot or "{}"))
            try:
                post = (
                    await db.scalars(select(Post).where(Post.id.in_(await changeable_among(db, job.owner_id, [post_id]))))
                ).first()
                if not post:
                    job.skipped += 1
                else:
                    changed = await analyze_and_maybe_apply(db, post, opts=opts, job=job, dry_run=bool(job.dry_run))
                    await db.refresh(job)
                    if job.cancel_requested or job.status == "cancelling":
                        job.status = "cancelled"
                        job.finished_at = datetime.utcnow()
                        await db.commit()
                        return
                    if changed:
                        job.tagged += 1
                    else:
                        job.skipped += 1
                job.processed += 1
                await db.commit()
            except Exception as exc:  # noqa: BLE001
                if job:
                    job.failed += 1
                    job.processed += 1
                    told = isinstance(exc, NoModelOutput)
                    job.error = str(exc) if told else unexpected(f"Tagging post #{post_id}", exc)
                    await db.commit()
            if job and job.processed >= EARLY_FAILURE_LIMIT and job.failed == job.processed:
                job.status = "failed"
                job.error = (
                    f"Stopped after the first {job.processed} posts all failed ({job.error}). "
                    "Check that the enabled models are installed and downloaded."
                )
                job.finished_at = datetime.utcnow()
                await db.commit()
                return

    async with async_session() as db:
        job = await db.get(AutoTagJob, job_id)
        if job:
            job.status = "completed"
            job.finished_at = datetime.utcnow()
            await db.commit()


async def analyze_and_maybe_apply(db, post: Post, *, opts: AutoTagOptions, job: AutoTagJob, dry_run: bool = True) -> bool:
    tags_before, safety_before = await tag_names(db, post.id), post.safety
    result = await tag_post(post, opts)

    if no_model_output(result):
        # Writing now would stamp only the media-type and provenance tags and
        # mark the post done. Record the failure and leave the post alone.
        db.add(AutoTagSuggestion(
            job_id=job.id,
            post_id=post.id,
            status="failed",
            suggested_tags=json.dumps(sorted(tags_before)),
            suggested_safety=safety_before,
            evidence=json.dumps(result.evidence or {"error": result.error}),
            model=result.model,
            error=result.error,
        ))
        raise NoModelOutput(result.error)

    await merge_similar_post_tags(
        db, result, post.phash, post.id, opts, owner_id=post.owner_id, size=(post.width, post.height)
    )

    # The models may have taken minutes.
    await hold_writes(db)
    if not await changeable_among(db, job.owner_id, [post.id]):
        return False
    await db.refresh(post)
    now = await tag_names(db, post.id)
    found, categories = merge_with_existing([], result, opts)
    added, safety = await what_is_new(
        db, post, found, result.safety, opts,
        tags_before=tags_before, safety_before=safety_before, unsafe_seen=result.unsafe_seen,
    )
    changed = bool(added) or safety != post.safety

    evidence = dict(result.evidence or {})
    evidence["categories"] = categories
    evidence["displayNames"] = result.display_names
    # For applying it later: what the post has no more by then was taken off by somebody.
    evidence["tagsBefore"] = sorted(tags_before | now)
    evidence["safetyBefore"] = safety_before
    suggestion = AutoTagSuggestion(
        job_id=job.id,
        post_id=post.id,
        status="suggested" if dry_run else ("applied" if changed else "skipped"),
        suggested_tags=json.dumps([*sorted(now), *added]),
        suggested_safety=safety,
        evidence=json.dumps(evidence),
        model=result.model,
        error=result.error,
        applied_at=datetime.utcnow() if changed and not dry_run else None,
    )
    db.add(suggestion)

    if not dry_run:
        await add_to_post(
            db, post, found, added, safety,
            user_id=job.owner_id, categories=categories, display_names=result.display_names,
        )
        # The description is worth keeping even when the post already had every tag.
        if opts.saveSemanticAnalysis:
            await save_analysis_from_result(db, post.id, result, opts=opts, profile=f"bulk:{job.mode}")
    return changed


async def cancel_job(job_id: int) -> dict:
    async with async_session() as db:
        job = await db.get(AutoTagJob, job_id)
        if not job:
            raise ValueError("job not found")
        job.cancel_requested = True
        waiting = next((entry for entry in _waiting if entry.job_id == job_id), None)
        if waiting:
            # Nothing has run yet, so there is nothing to wait for.
            _waiting.remove(waiting)
            job.status = "cancelled"
            job.finished_at = datetime.utcnow()
        elif job.status in {"queued", "running"}:
            job.status = "cancelling"
        await db.commit()
        await db.refresh(job)
        return job.to_dict()


async def end_jobs_of(owner_id: int) -> None:
    """Cancel the account's job, and wait until it has let go of the post it was at."""
    cancelled = set()
    while _has_unfinished_job(owner_id):
        for job_id in {job.job_id for job in _live_jobs() if job.owner_id == owner_id} - cancelled:
            await cancel_job(job_id)
            cancelled.add(job_id)
        await asyncio.sleep(0.1)


async def job_suggestions(job_id: int, *, page: int, limit: int) -> list[dict]:
    async with async_session() as db:
        result = await db.execute(
            select(AutoTagSuggestion)
            .where(AutoTagSuggestion.job_id == job_id)
            .order_by(AutoTagSuggestion.id)
            .offset((page - 1) * limit)
            .limit(limit)
        )
        return [row.to_dict() for row in result.scalars().all()]


async def apply_job_suggestions(job_id: int) -> dict:
    async with async_session() as db:
        job = await db.get(AutoTagJob, job_id)
        if not job:
            raise ValueError("job not found")
        to_apply = select(AutoTagSuggestion).where(
            AutoTagSuggestion.job_id == job_id,
            AutoTagSuggestion.status == "suggested",
            AutoTagSuggestion.error.is_(None),
        )
        # Applying a whole job's suggestions changes tags across many posts;
        # back up first so the bulk change can be rolled back if needed.
        if (await db.scalars(to_apply.with_only_columns(AutoTagSuggestion.id).limit(1))).first() is not None:
            await _copy_database(f"pre-apply-job-{job_id}")
        opts = validate_options(json.loads(job.settings_snapshot or "{}"))
        applied = 0
        await hold_writes(db)
        for suggestion in (await db.scalars(to_apply)).all():
            changeable = await changeable_among(db, job.owner_id, [suggestion.post_id])
            post = await db.get(Post, suggestion.post_id) if changeable else None
            if not post:
                suggestion.status = "skipped"
                continue
            await _apply_suggestion(db, post, suggestion, opts, job)
            suggestion.status = "applied"
            suggestion.applied_at = datetime.utcnow()
            applied += 1
        await db.commit()
        return {"jobId": job_id, "applied": applied}


async def _apply_suggestion(
    db, post: Post, suggestion: AutoTagSuggestion, opts: AutoTagOptions, job: AutoTagJob
) -> None:
    try:
        found = json.loads(suggestion.suggested_tags or "[]")
        evidence = json.loads(suggestion.evidence or "{}")
    except ValueError:
        found, evidence = [], {}
    categories = evidence.get("categories") or {}
    verdict = suggestion.suggested_safety
    if "tagsBefore" in evidence:
        tags_before, safety_before = set(evidence.pop("tagsBefore")), evidence.pop("safetyBefore")
    elif post.updated_at and suggestion.created_at and post.updated_at > suggestion.created_at:
        # Suggested by a version that did not store the post as it was, and somebody changed the post
        # since. What no model gave a category was most likely the post's own tag, so where it is
        # missing it was taken off; and whether the rating is still the one of then nobody knows.
        tags_before, safety_before, verdict = set(found) - set(categories), post.safety, None
    else:
        tags_before, safety_before = set(), post.safety
        if post.safety == "unsafe":  # nor was it stored whether a model disagreed with a milder verdict
            verdict = None
    added, safety = await what_is_new(
        db, post, found, verdict, opts, tags_before=tags_before, safety_before=safety_before
    )
    await add_to_post(
        db, post, found, added, safety,
        user_id=job.owner_id, categories=categories, display_names=evidence.get("displayNames") or {},
    )
    if opts.saveSemanticAnalysis:
        await save_analysis_from_result(
            db,
            post.id,
            {"evidence": evidence, "model": suggestion.model, "durationMs": evidence.get("durationMs")},
            opts=opts,
            profile=f"bulk:{job.mode}",
        )
