"""The installation itself: settings, updates, restarts, diagnostics and the tray icon."""
from .readiness import database_answers
from .restart import (
    INSTANCE,
    exit_if_restarting,
    exit_when_server_stops,
    register_restart_handler,
    restart_pending,
    wait_for_previous_copy,
)
from .tray import start_windows_tray
from .ytdlp_updates import update_ytdlp_if_due

__all__ = [
    "INSTANCE",
    "database_answers",
    "exit_if_restarting",
    "exit_when_server_stops",
    "register_restart_handler",
    "restart_pending",
    "start_windows_tray",
    "update_ytdlp_if_due",
    "wait_for_previous_copy",
]
