"""Settings management service."""
import json
import logging
from pathlib import Path
from typing import Optional

logger = logging.getLogger(__name__)


class SettingsManager:
    """Manages application settings stored in a JSON file."""
    
    def __init__(self, config_file: Path):
        self.config_file = config_file
        self.config_file.parent.mkdir(parents=True, exist_ok=True)
    
    def load_settings(self) -> dict:
        """Load settings from config file."""
        if self.config_file.exists():
            try:
                with open(self.config_file, 'r', encoding='utf-8-sig') as f:
                    return json.load(f)
            except Exception as e:
                logger.error(f"Failed to load settings: {e}")
                return {}
        return {}
    
    def save_settings(self, settings: dict) -> None:
        """Save settings to config file."""
        try:
            with open(self.config_file, 'w', encoding='utf-8') as f:
                json.dump(settings, f, indent=2, ensure_ascii=False)
        except Exception as e:
            logger.error(f"Failed to save settings: {e}")
            raise
    
    def get_data_dir(self) -> Optional[str]:
        """Get the configured data directory path."""
        settings = self.load_settings()
        return settings.get('data_dir')
    
    def set_data_dir(self, data_dir: str) -> None:
        """Set the data directory path."""
        settings = self.load_settings()
        settings['data_dir'] = data_dir
        self.save_settings(settings)

    def get_auto_tag_settings(self) -> dict:
        """Get persisted auto-tag settings."""
        settings = self.load_settings()
        return dict(settings.get("auto_tagging") or {})

    def set_auto_tag_settings(self, auto_tagging: dict) -> None:
        """Persist auto-tag settings without disturbing other settings."""
        settings = self.load_settings()
        settings["auto_tagging"] = auto_tagging
        self.save_settings(settings)

    def get_ytdlp_settings(self) -> dict:
        """Get persisted yt-dlp update settings."""
        settings = self.load_settings()
        return dict(settings.get("ytdlp") or {})

    def set_ytdlp_settings(self, ytdlp: dict) -> None:
        """Persist yt-dlp update settings without disturbing other settings."""
        settings = self.load_settings()
        settings["ytdlp"] = ytdlp
        self.save_settings(settings)

    def get_update_settings(self) -> dict:
        """Get persisted app update settings."""
        settings = self.load_settings()
        return dict(settings.get("updates") or {})

    def set_update_settings(self, updates: dict) -> None:
        """Persist app update settings without disturbing other settings."""
        settings = self.load_settings()
        settings["updates"] = updates
        self.save_settings(settings)

    def get_server_settings(self) -> dict:
        """Get persisted server bind/CORS settings."""
        settings = self.load_settings()
        return dict(settings.get("server") or {})

    def set_server_settings(self, server: dict) -> None:
        """Persist server bind/CORS settings without disturbing other settings."""
        settings = self.load_settings()
        settings["server"] = server
        self.save_settings(settings)

    def get_extension_settings(self) -> dict:
        """Get persisted browser-extension defaults."""
        settings = self.load_settings()
        return dict(settings.get("extension") or {})

    def set_extension_settings(self, extension: dict) -> None:
        """Persist browser-extension defaults without disturbing other settings."""
        settings = self.load_settings()
        settings["extension"] = extension
        self.save_settings(settings)

    def get_booru_search_settings(self) -> dict:
        """Get the instance-wide booru search switch ({"enabled": bool}; empty when unset)."""
        settings = self.load_settings()
        return dict(settings.get("booruSearch") or {})

    def set_booru_search_settings(self, values: dict) -> None:
        """Persist the booru search switch without disturbing other settings."""
        settings = self.load_settings()
        settings["booruSearch"] = values
        self.save_settings(settings)

    def get_ai_model_defaults(self) -> dict:
        """Get persisted default model choices shared by app and extension AI previews."""
        settings = self.load_settings()
        return dict(settings.get("aiModelDefaults") or {})

    def set_ai_model_defaults(self, defaults: dict) -> None:
        """Persist shared default model choices without disturbing other settings."""
        settings = self.load_settings()
        settings["aiModelDefaults"] = defaults
        self.save_settings(settings)

    def get_huggingface_token(self) -> Optional[str]:
        """Get the locally stored Hugging Face token, if configured."""
        settings = self.load_settings()
        token = settings.get("huggingface_token")
        return str(token) if token else None

    def set_huggingface_token(self, token: str) -> None:
        """Persist a Hugging Face token locally."""
        settings = self.load_settings()
        settings["huggingface_token"] = token.strip()
        self.save_settings(settings)

    def delete_huggingface_token(self) -> None:
        """Remove the locally stored Hugging Face token."""
        settings = self.load_settings()
        settings.pop("huggingface_token", None)
        self.save_settings(settings)

    def get_gelbooru_credentials(self) -> tuple[Optional[str], Optional[str]]:
        """Get the locally stored Gelbooru user ID and API key."""
        settings = self.load_settings()
        user_id = settings.get("gelbooru_user_id")
        api_key = settings.get("gelbooru_api_key")
        return (
            str(user_id).strip() if user_id else None,
            str(api_key).strip() if api_key else None,
        )

    def set_gelbooru_credentials(self, user_id: str, api_key: str) -> None:
        """Persist Gelbooru API credentials locally."""
        settings = self.load_settings()
        settings["gelbooru_user_id"] = str(user_id).strip()
        settings["gelbooru_api_key"] = str(api_key).strip()
        self.save_settings(settings)

    def delete_gelbooru_credentials(self) -> None:
        """Remove locally stored Gelbooru API credentials."""
        settings = self.load_settings()
        settings.pop("gelbooru_user_id", None)
        settings.pop("gelbooru_api_key", None)
        self.save_settings(settings)

    def get_tagger_worker_token(self) -> Optional[str]:
        """Get the shared token used to authenticate remote tagger-worker calls."""
        settings = self.load_settings()
        token = settings.get("tagger_worker_token")
        return str(token) if token else None

    def set_tagger_worker_token(self, token: str) -> None:
        """Persist the tagger-worker token locally."""
        settings = self.load_settings()
        settings["tagger_worker_token"] = token.strip()
        self.save_settings(settings)

    def delete_tagger_worker_token(self) -> None:
        """Remove the locally stored tagger-worker token."""
        settings = self.load_settings()
        settings.pop("tagger_worker_token", None)
        self.save_settings(settings)

    def normalize_path(self, path_str: str) -> str:
        """Normalize path for cross-platform compatibility."""
        # Convert to Path object to handle both Windows and Unix paths
        path = Path(path_str)
        # Return as string, using forward slashes for consistency
        # Path will handle the actual OS-specific separators
        return str(path.resolve())
