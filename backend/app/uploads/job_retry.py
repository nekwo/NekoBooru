"""Starting a failed, cancelled or interrupted upload job again."""
from __future__ import annotations


from .job_stages import new_stages
from .clip_jobs import run_probe, run_render, run_sample
from .file_jobs import run_direct, run_fediverse
from .job_state import JobError, refuse_another_job, require_job, snapshot, start, update_job
from .ytdlp import forget_cookies, lend_cookies

# What does each, and the status it has meanwhile.
_RUNNERS = {
    "probe": (run_probe, "probing"),
    "sample": (run_sample, "sampling"),
    "render": (run_render, "rendering"),
    "direct": (run_direct, "downloading"),
    "fediverse": (run_fediverse, "downloading"),
}


async def retry_signed_in(job_id: str, cookies: str) -> dict:
    """Try a clip again with the sign-in its owner's browser lends it."""
    if (await require_job(job_id)).kind != "remote_clip":
        raise JobError("retry_not_allowed", "Only a clip from a video link can use a sign-in.")
    lend_cookies(job_id, cookies)
    try:
        return await retry(job_id)
    except BaseException:
        forget_cookies(job_id)
        raise


async def retry(job_id: str) -> dict:
    job = await require_job(job_id)
    if job.status not in {"failed", "cancelled", "interrupted"}:
        raise JobError("retry_not_allowed", "Only failed, cancelled, or interrupted jobs can be retried.")
    if job.kind == "save":
        raise JobError("retry_not_allowed", "The file is still an upload. Save that again.")
    await refuse_another_job(job.owner_id)
    operation = job.operation or "probe"
    if operation == "publish":
        stable_status = "render_ready" if job.kind == "remote_clip" else "content_ready"
        await update_job(job_id, status=stable_status, operation=None, ready_for="publish", overall_progress=100, message="Ready to retry publication", stages=[], metrics={}, error=None, cancel_requested=False)
        return await snapshot(job_id)
    if job.kind == "local":
        await update_job(job_id, status="created", operation="upload", ready_for="content", overall_progress=0, message="Ready for file content", stages=new_stages("upload"), metrics={}, error=None, cancel_requested=False)
        return await snapshot(job_id)
    runner, status = _RUNNERS.get(operation, _RUNNERS["probe"])
    # Said at once: whoever asks before it runs would still be told that it failed.
    await start(job_id, runner, status=status, error=None)
    return await snapshot(job_id)
