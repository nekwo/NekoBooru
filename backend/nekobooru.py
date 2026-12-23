#!/usr/bin/env python
"""NekoBooru standalone entry point for PyInstaller builds."""

import sys

from app.ytdlp import CHILD_ARGUMENT

if sys.argv[1:2] == [CHILD_ARGUMENT]:
    # Started by the running app to be its yt-dlp, before all that only the app needs is loaded.
    from app.ytdlp.child import main as run_ytdlp

    run_ytdlp()
    sys.exit()

import atexit
import json
import logging
import logging.config
import os
import socket
import subprocess
import threading
import time
from pathlib import Path
from urllib.error import URLError
from urllib.request import urlopen

from app.next_copy import tell_previous_copy_why
from app.quick_load import quick_load

tell_previous_copy_why(sys.argv[1:])
everything_loaded = quick_load(hurry=len(sys.argv) > 1)  # the next copy is started with arguments

import uvicorn
# Loaded only when the server starts otherwise: in a restart, while nobody answers.
import uvicorn.lifespan.on
import uvicorn.loops.asyncio
import uvicorn.loops.auto
import uvicorn.protocols.http.auto
from app.ai_runtime_link import link_ai_runtime

link_ai_runtime()

from app.ai import wait_for_own_worker
from app.core import settings
from app.main import app
from app.runtime_paths import runtime_paths
from app.system import (
    exit_when_server_stops,
    register_restart_handler,
    start_windows_tray,
    wait_for_previous_copy,
)

everything_loaded()

_INSTANCE_LOCK_FILE = None
_AI_WORKER_PROCESS = None
_AI_WORKER_STARTS_WITHIN_SECONDS = 120
_WINDOWS_SHUTDOWN_EVENT = None
_WINDOWS_SHUTDOWN_EVENT_NAME = r"Local\NekoBooruShutdown"

logger = logging.getLogger("nekobooru")


def configure_packaged_logging() -> Path:
    """Configure logging without console streams for windowed packaged builds."""
    runtime_paths.logs_dir.mkdir(parents=True, exist_ok=True)
    log_path = runtime_paths.logs_dir / "nekobooru-server.log"
    logging.config.dictConfig(
        {
            "version": 1,
            "disable_existing_loggers": False,
            "formatters": {
                "default": {
                    "format": "%(asctime)s - %(name)s - %(levelname)s - %(message)s"
                }
            },
            "handlers": {
                "file": {
                    "class": "logging.handlers.RotatingFileHandler",
                    "formatter": "default",
                    "filename": str(log_path),
                    "maxBytes": 5_000_000,
                    "backupCount": 3,
                    "encoding": "utf-8",
                }
            },
            "root": {"level": "INFO", "handlers": ["file"]},
            "loggers": {
                "uvicorn": {"level": "INFO", "handlers": ["file"], "propagate": False},
                "uvicorn.error": {"level": "INFO", "handlers": ["file"], "propagate": False},
                "uvicorn.access": {"level": "WARNING", "handlers": ["file"], "propagate": False},
            },
        }
    )
    return log_path


def _port_is_free() -> bool:
    try:
        with socket.create_server((settings.host, settings.port)):
            return True
    except OSError:
        return False


def existing_instance_is_running() -> bool:
    if not runtime_paths.packaged:
        return False
    if _port_is_free():
        return False  # asking a port nobody listens on takes Windows two seconds
    try:
        with urlopen(f"http://{settings.host}:{settings.port}/api/health", timeout=1.5) as response:
            payload = json.loads(response.read().decode("utf-8"))
        return payload.get("status") == "ok" and payload.get("service") == settings.app_name
    except (OSError, URLError, TimeoutError, json.JSONDecodeError):
        return False


def acquire_packaged_instance_lock() -> bool:
    """Prevent duplicate installed/packaged app instances.

    Source/dev mode intentionally does not use this lock so developers can run
    dev servers while testing a packaged install on another port.
    """
    global _INSTANCE_LOCK_FILE
    if not runtime_paths.packaged:
        return True

    runtime_paths.config_dir.mkdir(parents=True, exist_ok=True)
    lock_path = runtime_paths.config_dir / "nekobooru-instance.lock"
    lock_file = open(lock_path, "a+b")

    if os.name == "nt":
        import msvcrt

        try:
            msvcrt.locking(lock_file.fileno(), msvcrt.LK_NBLCK, 1)
        except OSError:
            lock_file.close()
            return False
    else:
        import fcntl

        try:
            fcntl.flock(lock_file.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            lock_file.close()
            return False

    _INSTANCE_LOCK_FILE = lock_file
    atexit.register(release_packaged_instance_lock)
    return True


def release_packaged_instance_lock():
    global _INSTANCE_LOCK_FILE
    if not _INSTANCE_LOCK_FILE:
        return
    try:
        if os.name == "nt":
            import msvcrt

            _INSTANCE_LOCK_FILE.seek(0)
            msvcrt.locking(_INSTANCE_LOCK_FILE.fileno(), msvcrt.LK_UNLCK, 1)
        else:
            import fcntl

            fcntl.flock(_INSTANCE_LOCK_FILE.fileno(), fcntl.LOCK_UN)
    finally:
        _INSTANCE_LOCK_FILE.close()
        _INSTANCE_LOCK_FILE = None


def start_packaged_ai_worker(server: uvicorn.Server) -> None:
    """Have the managed local AI worker of packaged local-AI installs started once the server answers.

    Nobody waits for it but who wants something tagged. It opens the same database, which the server upgrades first.
    """
    if not runtime_paths.packaged or os.environ.get("NEKO_AI_WORKER"):
        return
    installer = _settings_section("installer")
    if installer.get("aiProfile") not in {"cpu", "gpu-cu128", "gpu-cu126-legacy"}:
        return
    worker_port = int(settings.port) + 1
    worker_python = runtime_paths.ai_venv_dir / "Scripts" / "python.exe" if os.name == "nt" else runtime_paths.ai_venv_dir / "bin" / "python"
    worker_script = runtime_paths.app_dir / "worker-backend" / "run_prod.py"
    if not worker_python.exists() or not worker_script.exists():
        return
    over = wait_for_own_worker(f"http://127.0.0.1:{worker_port}")

    def start() -> None:
        try:
            while not server.started:
                time.sleep(0.05)
            if not _health_ok(worker_port) and not server.should_exit:
                _run_ai_worker(worker_python, worker_script, worker_port)
        except OSError as exc:
            logger.error("Could not start the local AI worker: %s", exc)
        finally:
            over()

    atexit.register(stop_packaged_ai_worker)
    threading.Thread(target=start, name="NekoBooruAiWorkerStart", daemon=True).start()


def _run_ai_worker(worker_python: Path, worker_script: Path, worker_port: int) -> None:
    """Start it, and return when it answers or has ended."""
    global _AI_WORKER_PROCESS
    runtime_paths.logs_dir.mkdir(parents=True, exist_ok=True)
    out_log = open(runtime_paths.logs_dir / "local-ai-worker.out.log", "a", encoding="utf-8")
    err_log = open(runtime_paths.logs_dir / "local-ai-worker.err.log", "a", encoding="utf-8")
    env = _worker_base_env()
    env.update(
        {
        "NEKO_AI_WORKER": "1",
        "NEKO_PACKAGED": "1",
        "NEKO_APP_DIR": str(runtime_paths.app_dir),
        "NEKO_HOST": "127.0.0.1",
        "NEKO_PORT": str(worker_port),
        "NEKO_CONFIG_DIR": str(runtime_paths.config_dir),
        "NEKO_DATA_DIR": str(runtime_paths.data_dir),
        "NEKO_LOGS_DIR": str(runtime_paths.logs_dir),
        "NEKO_MODELS_DIR": str(runtime_paths.models_dir),
        "NEKO_RUNTIMES_DIR": str(runtime_paths.runtimes_dir),
        "NEKO_AI_VENV": str(runtime_paths.ai_venv_dir),
        "NEKO_CACHE_DIR": str(runtime_paths.cache_dir),
        "PYTHONNOUSERSITE": "1",
        }
    )
    if os.name == "nt":
        env["VIRTUAL_ENV"] = str(runtime_paths.ai_venv_dir)
        env["PATH"] = os.pathsep.join(
            [
                str(runtime_paths.ai_venv_dir / "Scripts"),
                str(runtime_paths.ai_venv_dir),
                env.get("PATH", ""),
            ]
        )
    creationflags = subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0
    dll_reset = _temporarily_reset_windows_dll_directory()
    try:
        process = _AI_WORKER_PROCESS = subprocess.Popen(
            [str(worker_python), str(worker_script)],
            cwd=str(worker_script.parent),
            env=env,
            stdout=out_log,
            stderr=err_log,
            creationflags=creationflags,
        )
    finally:
        _restore_windows_dll_directory(dll_reset)
        out_log.close()
        err_log.close()
    deadline = time.monotonic() + _AI_WORKER_STARTS_WITHIN_SECONDS
    while not _health_ok(worker_port):
        if process.poll() is not None or time.monotonic() > deadline:
            logger.error("The local AI worker does not answer. Its reason may be in %s", err_log.name)
            return
        time.sleep(0.25)


def _worker_base_env() -> dict[str, str]:
    """Return a minimal environment so the venv worker avoids PyInstaller DLLs."""
    keys = [
        "ALLUSERSPROFILE",
        "APPDATA",
        "COMSPEC",
        "HOMEDRIVE",
        "HOMEPATH",
        "LOCALAPPDATA",
        "NUMBER_OF_PROCESSORS",
        "OS",
        "PATHEXT",
        "PROCESSOR_ARCHITECTURE",
        "PROGRAMDATA",
        "PROGRAMFILES",
        "PROGRAMFILES(X86)",
        "SYSTEMDRIVE",
        "SYSTEMROOT",
        "TEMP",
        "TMP",
        "USERDOMAIN",
        "USERNAME",
        "USERPROFILE",
        "WINDIR",
    ]
    env = {key: value for key in keys if (value := os.environ.get(key))}
    if os.name == "nt":
        system_root = env.get("SYSTEMROOT") or r"C:\Windows"
        env["PATH"] = os.pathsep.join(
            [
                os.path.join(system_root, "System32"),
                os.path.join(system_root, "System32", "Wbem"),
                os.path.join(system_root, "System32", "WindowsPowerShell", "v1.0"),
                system_root,
            ]
        )
    else:
        env["PATH"] = os.environ.get("PATH", "/usr/local/bin:/usr/bin:/bin")
        for key in ("HOME", "LANG", "LC_ALL", "SHELL", "USER"):
            if value := os.environ.get(key):
                env[key] = value
    return env


def _temporarily_reset_windows_dll_directory():
    if os.name != "nt":
        return None
    try:
        import ctypes

        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel32.SetDllDirectoryW.argtypes = [ctypes.c_wchar_p]
        kernel32.SetDllDirectoryW.restype = ctypes.c_bool
        kernel32.SetDllDirectoryW(None)
        return kernel32
    except Exception:
        return None


def _restore_windows_dll_directory(kernel32) -> None:
    if os.name != "nt" or kernel32 is None:
        return
    try:
        bundle_dir = str(runtime_paths.bundle_dir)
        kernel32.SetDllDirectoryW(bundle_dir)
    except Exception:
        pass


def stop_packaged_ai_worker() -> None:
    global _AI_WORKER_PROCESS
    if not _AI_WORKER_PROCESS:
        return
    if _AI_WORKER_PROCESS.poll() is None:
        _AI_WORKER_PROCESS.terminate()
    _AI_WORKER_PROCESS = None


def start_windows_shutdown_event_listener(shutdown) -> None:
    """Let the Windows installer request a graceful packaged-app shutdown."""
    if os.name != "nt":
        return
    try:
        import ctypes

        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel32.CreateEventW.argtypes = [ctypes.c_void_p, ctypes.c_bool, ctypes.c_bool, ctypes.c_wchar_p]
        kernel32.CreateEventW.restype = ctypes.c_void_p
        kernel32.WaitForSingleObject.argtypes = [ctypes.c_void_p, ctypes.c_uint32]
        kernel32.WaitForSingleObject.restype = ctypes.c_uint32
        kernel32.ResetEvent.argtypes = [ctypes.c_void_p]
        kernel32.ResetEvent.restype = ctypes.c_bool

        handle = kernel32.CreateEventW(None, True, False, _WINDOWS_SHUTDOWN_EVENT_NAME)
        if not handle:
            raise ctypes.WinError(ctypes.get_last_error())
    except Exception as exc:
        print(f"Could not create installer shutdown event: {exc}")
        return

    global _WINDOWS_SHUTDOWN_EVENT
    _WINDOWS_SHUTDOWN_EVENT = handle

    def wait_for_shutdown():
        try:
            while True:
                result = kernel32.WaitForSingleObject(handle, 0xFFFFFFFF)
                if result == 0:
                    kernel32.ResetEvent(handle)
                    shutdown()
                    return
        except Exception as exc:
            print(f"Installer shutdown listener stopped: {exc}")

    threading.Thread(target=wait_for_shutdown, name="NekoBooruInstallerShutdown", daemon=True).start()


def _settings_section(name: str) -> dict:
    try:
        with open(runtime_paths.config_file, "r", encoding="utf-8-sig") as handle:
            value = json.load(handle).get(name) or {}
        return value if isinstance(value, dict) else {}
    except Exception:
        return {}


def _health_ok(port: int) -> bool:
    try:
        with urlopen(f"http://127.0.0.1:{port}/api/health", timeout=1.0) as response:
            payload = json.loads(response.read().decode("utf-8"))
        return payload.get("status") == "ok" and payload.get("service") == settings.app_name
    except (OSError, URLError, TimeoutError, json.JSONDecodeError):
        return False


def _own_unpacked_copy_env() -> dict[str, str]:
    """Make a packaged child unpack itself.

    By default it shares this process's unpacked folder, which is deleted when
    this process ends, and a restart outlives it.
    """
    return {**os.environ, "PYINSTALLER_RESET_ENVIRONMENT": "1"}


def _start_next(extra: list[str]) -> subprocess.Popen:
    kwargs = {}
    if os.name == "nt":
        kwargs["creationflags"] = subprocess.CREATE_NO_WINDOW | subprocess.DETACHED_PROCESS
    return subprocess.Popen(
        [sys.executable, *extra],
        cwd=str(runtime_paths.app_dir),
        env=_own_unpacked_copy_env(),
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        stdin=subprocess.DEVNULL,
        **kwargs,
    )


def _tray_icon_path() -> Path | None:
    candidates = [
        runtime_paths.bundle_dir / "frontend" / "favicon.ico",
        runtime_paths.app_dir / "frontend" / "favicon.ico",
        runtime_paths.app_dir / "frontend" / "public" / "favicon.ico",
    ]
    for candidate in candidates:
        if candidate.exists():
            return candidate
    return None


def main():
    wait_for_previous_copy(sys.argv[1:])

    if existing_instance_is_running():
        print(
            f"{settings.app_name} is already running at "
            f"http://localhost:{settings.port}."
        )
        return 0

    if not acquire_packaged_instance_lock():
        print(
            f"{settings.app_name} is already running as an installed app. "
            f"Open http://localhost:{settings.port} or close the existing instance first."
        )
        return 0

    log_path = configure_packaged_logging()

    print(f"\n{'='*50}")
    print(f"  {settings.app_name}")
    print(f"{'='*50}")
    print(f"  URL: http://localhost:{settings.port}")
    if settings.api_docs:
        print(f"  API Docs: http://localhost:{settings.port}/docs")
    print(f"  Database: {settings.database_path}")
    print(f"  Data Dir: {settings.data_dir}")
    print(f"  Log: {log_path}")
    print(f"{'='*50}\n")

    server = uvicorn.Server(
        uvicorn.Config(
            app,
            host=settings.host,
            port=settings.port,
            log_level="info",
            access_log=False,
            ws="none",  # the app has no WebSockets
            proxy_headers=False,  # core/visitor.py decides which proxy to believe
            log_config=None,
            timeout_graceful_shutdown=5,
        )
    )
    tray = start_windows_tray(
        app_name=settings.app_name,
        url=f"http://localhost:{settings.port}",
        icon_path=_tray_icon_path(),
        shutdown=lambda: setattr(server, "should_exit", True),
    )

    def stop_for_restart() -> None:
        if tray is not None:
            # The restart exit skips the finally below; take the icon down with it.
            atexit.register(tray.stop)
        exit_when_server_stops()
        server.should_exit = True

    register_restart_handler(_start_next, stop_for_restart)
    start_windows_shutdown_event_listener(lambda: setattr(server, "should_exit", True))
    start_packaged_ai_worker(server)
    try:
        server.run()
    finally:
        if tray is not None:
            try:
                tray.stop()
            except Exception:
                pass
    return 0


if __name__ == "__main__":
    sys.exit(main())
