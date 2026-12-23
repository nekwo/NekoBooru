"""Loading the program faster, for the launchers.

Python opens the thousand files of a start one after another. On a busy PC every
opening waits for the virus scanner, so they are opened many at a time here, ahead
of the imports that want them. Which ones: those the last start loaded. Nothing in
that list is run; Python still looks for every module itself and asks for the file
it found, and a file that was not read ahead is read as always.
"""
from __future__ import annotations

import gc
import importlib.machinery
import importlib.util
import os
import sys
import threading
from pathlib import Path

from .runtime_paths import is_frozen, runtime_paths

_READERS = 16
_NORMAL_PRIORITY, _ABOVE_NORMAL_PRIORITY = 0x20, 0x8000
# What was read ahead, until the import that wants it takes it.
_compiled: dict[str, bytes] = {}
_sources: dict[str, tuple[tuple, bytes]] = {}


class _Loader(importlib.machinery.SourceFileLoader):
    _source: bytes | None = None

    def path_stats(self, path: str):
        # Python compares a compiled file with these; a source is only good if it has not changed since it was read.
        stats = super().path_stats(path)
        read_at, source = _sources.pop(path, (None, None))
        self._source = source if read_at == (stats["mtime"], stats["size"]) else None
        return stats

    def get_data(self, path: str) -> bytes:
        if path == self.path:
            content, self._source = self._source, None
        else:
            content = _compiled.pop(path, None)
        return super().get_data(path) if content is None else content


def quick_load(*, hurry: bool):
    """Call before the program's imports, and what it returns after them.

    ``hurry``: go before other programs until then, on Windows. For the next copy
    in a restart, which somebody is waiting for.
    """
    gc.disable()  # everything loaded stays, so looking for garbage is wasted
    raised = hurry and os.name == "nt" and _change_priority(_NORMAL_PRIORITY, _ABOVE_NORMAL_PRIORITY)
    # A packaged app has its modules in one file.
    stop_reading = None if is_frozen() else _start_reading()

    def loaded() -> None:
        if stop_reading:
            stop_reading()
        if raised:
            _change_priority(_ABOVE_NORMAL_PRIORITY, _NORMAL_PRIORITY)
        gc.enable()

    return loaded


def _change_priority(old: int, new: int) -> bool:
    import ctypes

    kernel32 = ctypes.WinDLL("kernel32")
    kernel32.GetCurrentProcess.restype = ctypes.c_void_p
    process = ctypes.c_void_p(kernel32.GetCurrentProcess())
    return kernel32.GetPriorityClass(process) == old and bool(kernel32.SetPriorityClass(process, new))


def _start_reading():
    list_file = runtime_paths.cache_dir / "loaded-modules.txt"
    loaded_before = set(sys.modules)
    machinery = importlib.machinery
    hook = machinery.FileFinder.path_hook(
        (machinery.ExtensionFileLoader, machinery.EXTENSION_SUFFIXES),
        (_Loader, machinery.SOURCE_SUFFIXES),
        (machinery.SourcelessFileLoader, machinery.BYTECODE_SUFFIXES),
    )
    sys.path_hooks.insert(0, hook)
    sys.path_importer_cache.clear()
    try:
        listed = list_file.read_text(encoding="utf-8").splitlines()
    except (OSError, ValueError):
        listed = []
    ours = tuple(folder for folder in sys.path if folder)
    waiting = iter([path for path in listed if path.startswith(ours) and path.endswith(".py")])
    turn = threading.Lock()

    def read() -> None:
        while True:
            with turn:
                path = next(waiting, None)
            if path is None:
                return
            _read_module(path)

    for _ in range(_READERS if listed else 0):
        threading.Thread(target=read, daemon=True).start()

    def stop() -> None:
        sys.path_hooks.remove(hook)
        sys.path_importer_cache.clear()
        _compiled.clear()
        _sources.clear()
        loaded = [
            file
            for name, module in list(sys.modules.items())
            if name not in loaded_before
            and isinstance(file := getattr(module, "__file__", None), str)
            and file.endswith(".py")
        ]
        if loaded != listed:
            try:
                list_file.parent.mkdir(parents=True, exist_ok=True)
                list_file.write_text("\n".join(loaded), encoding="utf-8")
            except (OSError, ValueError):
                pass

    return stop


def _read_module(path: str) -> None:
    try:
        source = os.stat(path)
        compiled = importlib.util.cache_from_source(path)
        try:
            content = _compiled[compiled] = Path(compiled).read_bytes()
        except OSError:
            content = b""
        # It names the source it was made from. When that has changed since, as after an update, the source is wanted.
        made_from = [int(number) & 0xFFFFFFFF for number in (source.st_mtime, source.st_size)]
        if content[8:16] != b"".join(number.to_bytes(4, "little") for number in made_from):
            _sources[path] = (source.st_mtime, source.st_size), Path(path).read_bytes()
    except (OSError, ValueError, NotImplementedError):
        pass
