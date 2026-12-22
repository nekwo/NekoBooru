"""The upload defaults every account shares: AI model choices and the extension's switches."""
from __future__ import annotations

from ..ai import MIRRORED_MODEL_FLAGS, MODEL_FLAG_KEYS
from ..core import SettingsManager, settings


def ai_model_defaults(raw: dict | None = None) -> dict:
    if raw is None:
        manager = SettingsManager(settings.config_file)
        raw = manager.get_ai_model_defaults()
        if not raw:
            # Compatibility for settings saved before model defaults became shared.
            extension = manager.get_extension_settings()
            raw = extension.get("modelDefaults") if isinstance(extension.get("modelDefaults"), dict) else {}
    model_defaults = raw.get("modelDefaults") if isinstance(raw.get("modelDefaults"), dict) else raw
    model_defaults = model_defaults if isinstance(model_defaults, dict) else {}
    normalized_model_defaults = _normalize_stack(model_defaults)
    profile_defaults_raw = raw.get("profileDefaults") if isinstance(raw.get("profileDefaults"), dict) else {}
    profile_defaults = {}
    for profile in ("custom", "anime", "realistic"):
        raw_profile = profile_defaults_raw.get(profile) if isinstance(profile_defaults_raw, dict) else None
        if isinstance(raw_profile, dict):
            profile_defaults[profile] = _normalize_stack(raw_profile)
    if profile_defaults:
        if "custom" not in profile_defaults:
            profile_defaults["custom"] = normalized_model_defaults
        return {
            **normalized_model_defaults,
            "profileDefaults": profile_defaults,
        }
    return normalized_model_defaults


def _normalize_stack(model_defaults: dict) -> dict:
    model_defaults = model_defaults if isinstance(model_defaults, dict) else {}
    normalized_model_defaults = {}
    for key in MODEL_FLAG_KEYS:
        if key in model_defaults:
            normalized_model_defaults[key] = model_defaults.get(key) is True
    for mirror, source in MIRRORED_MODEL_FLAGS.items():
        if source in normalized_model_defaults and mirror not in normalized_model_defaults:
            normalized_model_defaults[mirror] = normalized_model_defaults[source]
    return normalized_model_defaults


def extension_settings(raw: dict | None = None) -> dict:
    raw = raw or SettingsManager(settings.config_file).get_extension_settings()
    return {
        "saveTweetTag": raw.get("saveTweetTag", True) is not False,
        "saveTweetUsername": raw.get("saveTweetUsername") is True,
        "saveSourcePageUrl": raw.get("saveSourcePageUrl", True) is not False,
        "saveMediaUrl": raw.get("saveMediaUrl") is True,
        "saveSemanticAnalysis": raw.get("saveSemanticAnalysis") is True,
        "modelDefaults": ai_model_defaults(),
    }


def save_ai_model_defaults(raw: dict) -> dict:
    model_defaults = ai_model_defaults(raw)
    SettingsManager(settings.config_file).set_ai_model_defaults(model_defaults)
    return model_defaults


def save_extension_settings(raw: dict) -> dict:
    """Save the extension's switches, and its model choices when it sends any."""
    if raw.get("modelDefaults"):
        save_ai_model_defaults(raw["modelDefaults"])
    saved = extension_settings(raw)
    SettingsManager(settings.config_file).set_extension_settings(
        {key: value for key, value in saved.items() if key != "modelDefaults"}
    )
    return saved
