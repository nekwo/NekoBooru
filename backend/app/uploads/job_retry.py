"""Starting a failed, cancelled or interrupted upload job again."""
from __future__ import annotations


from .job_stages import new_stages
from .clip_jobs import run_probe, run_render, run_sample
from .file_jobs import run_direct, run_fediverse
from .job_state import JobError, get_job, snapshot, start, update_job

_RUNNERS = {
    "probe": run_probe,
    "sample": run_sample,
    "render": run_render,
    "direct": run_direct,
    "fediverse": run_fediverse,
}


async def retry(job_id: str) -> dict:
    job = await get_job(job_id)
    if not job:
        raise JobError("job_not_found", "Upload job not found.")
    if job.status not in {"failed", "cancelled", "interrupted"}:
        raise JobError("retry_not_allowed", "Only failed, cancelled, or interrupted jobs can be retried.")
    operation = job.operation or "probe"
    if operation == "publish":
        stable_status = "render_ready" if job.kind == "remote_clip" else "content_ready"
        await update_job(job_id, status=stable_status, operation=None, ready_for="publish", overall_progress=100, message="Ready to retry publication", stages=[], metrics={}, error=None, cancel_requested=False)
        result = await snapshot(job_id)
        assert result is not None
        return result
    if job.kind == "local":
        await update_job(job_id, status="created", operation="upload", ready_for="content", overall_progress=0, message="Ready for file content", stages=new_stages("upload"), metrics={}, error=None, cancel_requested=False)
        result = await snapshot(job_id)
        assert result is not None
        return result
    await start(job_id, _RUNNERS.get(operation, run_probe))
    result = await snapshot(job_id)
    assert result is not None
    return result
