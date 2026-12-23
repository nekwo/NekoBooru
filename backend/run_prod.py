#!/usr/bin/env python
"""Production-style source launcher for NekoBooru."""

import os
import subprocess
import sys
from pathlib import Path


def _backend_dir() -> Path:
    return Path(__file__).resolve().parent


def _popen_hidden(args: list[str], log_path: Path | None = None) -> subprocess.Popen:
    kwargs = {}
    if os.name == "nt":
        startupinfo = subprocess.STARTUPINFO()
        startupinfo.dwFlags |= subprocess.STARTF_USESHOWWINDOW
        startupinfo.wShowWindow = subprocess.SW_HIDE
        kwargs["creationflags"] = (
            subprocess.CREATE_NO_WINDOW
            | subprocess.CREATE_NEW_PROCESS_GROUP
        )
        kwargs["startupinfo"] = startupinfo
    output = subprocess.DEVNULL
    if log_path is not None:
        log_path.parent.mkdir(parents=True, exist_ok=True)
        output = open(log_path, "ab")
    try:
        return subprocess.Popen(
            args,
            cwd=str(_backend_dir()),
            stdout=output,
            stderr=subprocess.STDOUT if log_path is not None else subprocess.DEVNULL,
            stdin=subprocess.DEVNULL,
            **kwargs,
        )
    finally:
        if log_path is not None:
            output.close()


def _logs_dir() -> Path:
    logs_dir = os.environ.get("NEKO_LOGS_DIR")
    return Path(logs_dir) if logs_dir else _backend_dir().parent / "logs"


def _server_log_path() -> Path:
    # The same file the extension's launcher writes, so a restarted server keeps
    # logging where the first one did instead of into DEVNULL.
    return _logs_dir() / "native-backend.log"


def _ensure_standard_streams() -> None:
    if sys.stdout is not None and sys.stderr is not None:
        return  # the program's own folder may be read-only, as in a container
    logs_dir = _logs_dir()
    logs_dir.mkdir(parents=True, exist_ok=True)
    if sys.stdout is None:
        sys.stdout = open(logs_dir / "dev-backend.out.log", "a", encoding="utf-8", buffering=1)
    if sys.stderr is None:
        sys.stderr = open(logs_dir / "dev-backend.err.log", "a", encoding="utf-8", buffering=1)


def _console_print(message: str) -> None:
    if sys.stdout is not None:
        print(message)


_ensure_standard_streams()


from app.quick_load import quick_load

everything_loaded = quick_load(hurry=len(sys.argv) > 1)  # the next copy is started with arguments

import uvicorn
# Loaded only when the server starts otherwise: in a restart, while nobody answers.
import uvicorn.lifespan.on
import uvicorn.loops.asyncio
import uvicorn.loops.auto
import uvicorn.protocols.http.auto
from app.ai_runtime_link import link_ai_runtime

link_ai_runtime()

from app.core import settings
from app.main import app
from app.system import exit_when_server_stops, register_restart_handler, wait_for_previous_copy

everything_loaded()


def _python_executable() -> str:
    scripts_dir = "Scripts" if os.name == "nt" else "bin"
    windowed_exe_name = "pythonw.exe" if os.name == "nt" else "python"
    console_exe_name = "python.exe" if os.name == "nt" else "python"
    repo_venv_dir = _backend_dir().parent / "venv" / scripts_dir
    candidates = [
        repo_venv_dir / windowed_exe_name,
        Path(sys.executable).with_name(windowed_exe_name),
        Path(sys.prefix) / scripts_dir / windowed_exe_name,
        repo_venv_dir / console_exe_name,
        Path(sys.prefix) / scripts_dir / console_exe_name,
        Path(sys.executable),
    ]
    for candidate in candidates:
        if candidate.exists():
            return str(candidate)
    return sys.executable


if __name__ == "__main__":
    wait_for_previous_copy(sys.argv[1:])
    _console_print(f"\n{'='*50}")
    _console_print(f"  {settings.app_name} - Production Server")
    _console_print(f"{'='*50}")
    _console_print(f"  URL: http://{settings.host}:{settings.port}")
    if settings.api_docs:
        _console_print(f"  API Docs: http://{settings.host}:{settings.port}/docs")
    _console_print(f"  Database: {settings.database_path}")
    _console_print(f"{'='*50}\n")

    server = uvicorn.Server(
        uvicorn.Config(
            app,
            host=settings.host,
            port=settings.port,
            reload=False,
            log_level="info",
            access_log=False,
            ws="none",  # the app has no WebSockets
            proxy_headers=False,  # core/visitor.py decides which proxy to believe
            # Without a cap, one long request (a slow video download, an open
            # progress stream) holds a restart hostage indefinitely.
            timeout_graceful_shutdown=5,
        )
    )

    def start_next(extra: list[str]) -> subprocess.Popen:
        return _popen_hidden([_python_executable(), "run_prod.py", *extra], log_path=_server_log_path())

    def stop() -> None:
        exit_when_server_stops()
        server.should_exit = True

    register_restart_handler(start_next, stop)
    server.run()
