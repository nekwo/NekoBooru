"""The server's terms: a text of the admin's. Having an account is agreeing; nothing is recorded."""
from __future__ import annotations

from ..core import SettingsManager, settings


def written_terms() -> dict:
    """The text as the admin left it, and whether it is shown."""
    saved = SettingsManager(settings.config_file).get_terms()
    return {"enabled": saved.get("enabled") is True, "text": str(saved.get("text") or "")}


def terms() -> str | None:
    """The text people are shown; None when there is none."""
    written = written_terms()
    return written["text"] if written["enabled"] and written["text"].strip() else None


def write_terms(enabled: bool, text: str) -> None:
    SettingsManager(settings.config_file).set_terms({"enabled": enabled, "text": text})
