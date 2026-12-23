"""How a restart's next copy tells the previous one why it could not start.

Kept free of app imports: they are what can fail. The previous copy goes on then, and it alone
writes to the log. Two programs cannot share a log that is renamed when it is full.
"""
from __future__ import annotations

import os
import sys
import traceback
from pathlib import Path

# A launcher called with this first is the next copy: it loads, then calls wait_for_previous_copy().
SUCCESSOR_ARG = "--nekobooru-successor"


def tell_previous_copy_why(argv: list[str]) -> None:
    """In the next copy, before the program's imports: an error that ends it is left for the previous copy."""
    if argv[:1] != [SUCCESSOR_ARG]:
        return

    def tell(*error) -> None:
        try:
            text = "".join(traceback.format_exception(*error))
            _reason_beside(Path(argv[2])).write_text(text, encoding="utf-8", errors="replace")
        finally:
            # Left to itself a packaged app shows the error in a window, and ends when somebody closes that.
            os._exit(1)

    sys.excepthook = tell


def nobody_to_tell() -> None:
    """In the next copy: the previous one is about to stop."""
    sys.excepthook = sys.__excepthook__


def why_it_failed(ready: Path) -> str | None:
    """In the previous copy, once: what the next one, which was to make the file ``ready``, left."""
    reason = _reason_beside(ready)
    try:
        return reason.read_text(encoding="utf-8").strip()
    except OSError:
        return None
    finally:
        reason.unlink(missing_ok=True)


def _reason_beside(ready: Path) -> Path:
    return ready.with_name(f"{ready.name}-failed")
