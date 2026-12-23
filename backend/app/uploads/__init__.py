"""Bringing files in: from the browser, a URL or a Fediverse post, and upload jobs."""
from ..library import before_leaving, save_large_files_with
from .job_state import cleanup_loop, end_jobs_of, recover_and_cleanup, stop_active_jobs
from .later import end_imports_of, stop_imports
from .pieces import remove_pieces_of
from .saving import save_large_upload
from .ytdlp import YtdlpFailed, run_ytdlp
from .ytdlp_copy import is_installed as ytdlp_is_installed
from .ytdlp_copy import new_copy as new_ytdlp_copy
from .ytdlp_copy import updated_copy as updated_ytdlp
from .ytdlp_copy import use_copy as use_ytdlp_copy

before_leaving(end_jobs_of)
before_leaving(end_imports_of)
before_leaving(remove_pieces_of)
save_large_files_with(save_large_upload)

__all__ = [
    "YtdlpFailed",
    "cleanup_loop",
    "new_ytdlp_copy",
    "recover_and_cleanup",
    "run_ytdlp",
    "stop_active_jobs",
    "stop_imports",
    "updated_ytdlp",
    "use_ytdlp_copy",
    "ytdlp_is_installed",
]
