"""The installation itself: settings, updates, restarts, diagnostics and the tray icon."""
from .readiness import database_answers
from .restart import (
    INSTANCE,
    WatchOpenRequests,
    exit_if_restarting,
    exit_when_server_stops,
    prepare_next_copy_with,
    register_restart_handler,
    restart_pending,
    restart_under_way,
    stop_early_for_restart,
    wait_for_previous_copy,
)
from .tray import start_windows_tray
from .ytdlp_updates import update_ytdlp_if_due

__all__ = [
    "INSTANCE",
    "WatchOpenRequests",
    "database_answers",
    "exit_if_restarting",
    "exit_when_server_stops",
    "prepare_next_copy_with",
    "register_restart_handler",
    "restart_pending",
    "restart_under_way",
    "start_windows_tray",
    "stop_early_for_restart",
    "update_ytdlp_if_due",
    "wait_for_previous_copy",
]
