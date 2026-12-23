"""Bringing files in: from the browser, a URL or a Fediverse post, and upload jobs."""
from ..library import before_leaving, save_large_files_with
from .job_state import cleanup_loop, end_jobs_of, recover_and_cleanup, stop_active_jobs
from .pieces import remove_pieces_of
from .saving import save_large_upload

before_leaving(end_jobs_of)
before_leaving(remove_pieces_of)
save_large_files_with(save_large_upload)

__all__ = [
    "cleanup_loop",
    "recover_and_cleanup",
    "stop_active_jobs",
]
