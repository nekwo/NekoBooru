"""The settings file: the choices made in the app, kept as JSON."""
import json
import logging
import shutil
import threading
import time
import uuid
from pathlib import Path
from typing import Optional

logger = logging.getLogger(__name__)

_saving = threading.Lock()


class SettingsManager:
    """Manages application settings stored in a JSON file."""
    
    def __init__(self, config_file: Path):
        self.config_file = config_file
        self.config_file.parent.mkdir(parents=True, exist_ok=True)
    
    def _read(self) -> dict:
        """The saved settings; raises when the file is there but cannot be read."""
        for attempt in range(20):
            try:
                text = self.config_file.read_text(encoding="utf-8-sig")
                break
            except FileNotFoundError:
                return {}
            except PermissionError:  # Windows, while the file is being replaced
                if attempt == 19:
                    raise
                time.sleep(0.05)
        # Nothing, or only NULs, is what a power cut during an older version's save leaves.
        return json.loads(text) if text.strip("\0 \t\r\n") else {}

    def load_settings(self) -> dict:
        """The saved settings, or none when they cannot be read."""
        try:
            return self._read()
        except (OSError, ValueError) as exc:
            logger.error("Failed to load settings: %s", exc)
            return {}

    def save_settings(self, settings: dict) -> None:
        """Replace the file in one step, so nobody ever reads half of it."""
        text = json.dumps(settings, indent=2, ensure_ascii=False)
        target = self.config_file.resolve()  # a link stays a link
        new = target.with_name(f"{target.name}.{uuid.uuid4().hex}.tmp")
        try:
            new.touch(mode=0o600)
            new.write_text(text, encoding="utf-8")
            if target.exists():
                shutil.copymode(target, new)
            for attempt in range(20):
                try:
                    new.replace(target)
                    return
                except PermissionError:  # Windows, while someone reads the file
                    if attempt == 19:
                        raise
                    time.sleep(0.05)
        finally:
            new.unlink(missing_ok=True)

    def _section(self, name: str) -> dict:
        return dict(self.load_settings().get(name) or {})

    def _change(self, change) -> None:
        # Not over a file that cannot be read: that would drop every other setting in it.
        with _saving:
            self.save_settings(change(self._read()))

    def _store(self, **values) -> None:
        """Save these top-level settings and leave the others alone."""
        self._change(lambda saved: {**saved, **values})

    def _forget(self, *names: str) -> None:
        self._change(lambda saved: {key: value for key, value in saved.items() if key not in names})

    def get_data_dir(self) -> Optional[str]:
        """Get the configured data directory path."""
        settings = self.load_settings()
        return settings.get('data_dir')
    
    def set_data_dir(self, data_dir: str) -> None:
        """Set the data directory path."""
        self._store(data_dir=data_dir)

    def get_auto_tag_settings(self) -> dict:
        """Get persisted auto-tag settings."""
        return self._section("auto_tagging")

    def set_auto_tag_settings(self, auto_tagging: dict) -> None:
        """Persist auto-tag settings."""
        self._store(auto_tagging=auto_tagging)

    def get_ytdlp_settings(self) -> dict:
        """Get persisted yt-dlp update settings."""
        return self._section("ytdlp")

    def set_ytdlp_settings(self, ytdlp: dict) -> None:
        """Persist yt-dlp update settings."""
        self._store(ytdlp=ytdlp)

    def ytdlp_cookies_for_everyone(self) -> bool:
        """Whether the cookies saved for yt-dlp are used for every account's downloads, not for admins' alone."""
        return self._section("ytdlp_cookies").get("forEveryone") is True

    def set_ytdlp_cookies_for_everyone(self, everyone: bool) -> None:
        self._store(ytdlp_cookies={"forEveryone": everyone})

    def get_update_settings(self) -> dict:
        """Get persisted app update settings."""
        return self._section("updates")

    def set_update_settings(self, updates: dict) -> None:
        """Persist app update settings."""
        self._store(updates=updates)

    def get_server_settings(self) -> dict:
        """Get persisted server bind/CORS settings."""
        return self._section("server")

    def set_server_settings(self, server: dict) -> None:
        """Persist server bind/CORS settings."""
        self._store(server=server)

    def get_extension_settings(self) -> dict:
        """Get persisted browser-extension defaults."""
        return self._section("extension")

    def set_extension_settings(self, extension: dict) -> None:
        """Persist browser-extension defaults."""
        self._store(extension=extension)

    def get_booru_search_settings(self) -> dict:
        """Get the instance-wide booru search switch ({"enabled": bool}; empty when unset)."""
        return self._section("booruSearch")

    def set_booru_search_settings(self, values: dict) -> None:
        """Persist the booru search switch."""
        self._store(booruSearch=values)

    def get_sign_up_settings(self) -> dict:
        """Get how people make accounts, and what a new one starts with ({"mode": "off" | "code" | "open",
        "newAccounts": {"storageLimit": int | None, "permissions": {tick: bool}}}; empty when unset)."""
        return self._section("signUp")

    def set_sign_up_settings(self, values: dict) -> None:
        """Persist how people make accounts, and what a new one starts with."""
        self._store(signUp=values)

    def get_hosting_settings(self) -> dict:
        """Get whether an admin said that other people use this server ({"forOthers": bool}; empty when unset)."""
        return self._section("hosting")

    def set_hosting_settings(self, values: dict) -> None:
        """Persist whether other people use this server."""
        self._store(hosting=values)

    def get_terms(self) -> dict:
        """Get the server's terms ({"enabled": bool, "text": str}; empty when unset)."""
        return self._section("terms")

    def set_terms(self, values: dict) -> None:
        """Persist the server's terms."""
        self._store(terms=values)

    def get_image_cdn(self) -> dict:
        """Get the image CDN as library/image_cdn.py keeps it, its keys included (empty when unset)."""
        return self._section("imageCdn")

    def set_image_cdn(self, values: dict) -> None:
        """Persist the image CDN."""
        self._store(imageCdn=values)

    def get_deleted_posts_settings(self) -> dict:
        """Get how long deleted posts keep their file ({"days": int | None}; empty when unset)."""
        return self._section("deletedPosts")

    def set_deleted_posts_settings(self, values: dict) -> None:
        """Persist how long deleted posts keep their file."""
        self._store(deletedPosts=values)

    def get_publishing_settings(self) -> dict:
        """Get whether accounts may publish boorus ({"enabled": bool}; empty when unset)."""
        return self._section("publishing")

    def set_publishing_settings(self, values: dict) -> None:
        """Persist whether accounts may publish boorus."""
        self._store(publishing=values)

    def get_invite_settings(self) -> dict:
        """Get whether accounts may invite people on other servers ({"enabled": bool}; empty when unset)."""
        return self._section("invites")

    def set_invite_settings(self, values: dict) -> None:
        """Persist whether accounts may invite people on other servers."""
        self._store(invites=values)

    def get_directory_settings(self) -> dict:
        """Get whether boorus of other servers may apply to this server's list ({"taking": bool, "address": str})."""
        return self._section("directory")

    def set_directory_settings(self, values: dict) -> None:
        """Persist whether applications to this server's list are taken."""
        self._store(directory=values)

    def get_moved_settings(self) -> dict:
        """Get where this server says it was before ({"from": str, "address": str}; empty when it never moved)."""
        return self._section("moved")

    def set_moved_settings(self, values: dict) -> None:
        """Persist where this server was before."""
        self._store(moved=values)

    def get_lists_applied_to(self) -> list[str]:
        """Get the servers whose list a booru of this one asked to be on, the latest last."""
        return list(self.load_settings().get("listsAppliedTo") or [])

    def set_lists_applied_to(self, servers: list[str]) -> None:
        """Persist the servers whose list a booru of this one asked to be on."""
        self._store(listsAppliedTo=servers)

    def get_ai_model_defaults(self) -> dict:
        """Get persisted default model choices shared by app and extension AI previews."""
        return self._section("aiModelDefaults")

    def set_ai_model_defaults(self, defaults: dict) -> None:
        """Persist shared default model choices."""
        self._store(aiModelDefaults=defaults)

    def get_huggingface_token(self) -> Optional[str]:
        """Get the locally stored Hugging Face token, if configured."""
        settings = self.load_settings()
        token = settings.get("huggingface_token")
        return str(token) if token else None

    def set_huggingface_token(self, token: str) -> None:
        """Persist a Hugging Face token locally."""
        self._store(huggingface_token=token.strip())

    def delete_huggingface_token(self) -> None:
        """Remove the locally stored Hugging Face token."""
        self._forget("huggingface_token")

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
        self._store(gelbooru_user_id=str(user_id).strip(), gelbooru_api_key=str(api_key).strip())

    def delete_gelbooru_credentials(self) -> None:
        """Remove locally stored Gelbooru API credentials."""
        self._forget("gelbooru_user_id", "gelbooru_api_key")

    def get_tagger_worker_token(self) -> Optional[str]:
        """Get the shared token used to authenticate remote tagger-worker calls."""
        settings = self.load_settings()
        token = settings.get("tagger_worker_token")
        return str(token) if token else None

    def set_tagger_worker_token(self, token: str) -> None:
        """Persist the tagger-worker token locally."""
        self._store(tagger_worker_token=token.strip())

    def delete_tagger_worker_token(self) -> None:
        """Remove the locally stored tagger-worker token."""
        self._forget("tagger_worker_token")

    def normalize_path(self, path_str: str) -> str:
        """Normalize path for cross-platform compatibility."""
        # Convert to Path object to handle both Windows and Unix paths
        path = Path(path_str)
        # Return as string, using forward slashes for consistency
        # Path will handle the actual OS-specific separators
        return str(path.resolve())
