"""The installation itself: settings, updates, restarts, diagnostics and the tray icon."""
from .restart import exit_if_restarting, exit_when_server_stops, register_restart_handler, restart_pending
from .tray import start_windows_tray
from .ytdlp_updates import maybe_update_on_startup

__all__ = [
    "exit_if_restarting",
    "exit_when_server_stops",
    "maybe_update_on_startup",
    "register_restart_handler",
    "restart_pending",
    "start_windows_tray",
]
