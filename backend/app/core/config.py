import os
import re
from functools import lru_cache
from ipaddress import IPv4Network, IPv6Network, ip_network
from pathlib import Path
from pydantic import SecretStr, field_validator, model_validator
from pydantic_settings import BaseSettings
from ..public_addresses import follow_settings
from ..runtime_paths import runtime_paths
from .settings_store import SettingsManager


def get_base_dir() -> Path:
    """Get the base directory, handling both normal and PyInstaller frozen modes."""
    return runtime_paths.app_dir


@lru_cache(maxsize=64)
def _resolved(value: str) -> Path:
    # Kept, since this asks the disk and every picture a visitor sees needs several of these folders.
    return Path(value).expanduser().resolve()


def _env_dir(name: str) -> Path | None:
    value = os.environ.get(name)
    return _resolved(value) if value else None


def get_bundle_dir() -> Path:
    """Get the bundle directory where internal resources are stored."""
    return runtime_paths.bundle_dir


@lru_cache(maxsize=8)
def parse_networks(value: str) -> tuple[IPv4Network | IPv6Network, ...]:
    """The addresses and ranges of a comma-separated list."""
    return tuple(ip_network(entry.strip(), strict=False) for entry in value.split(",") if entry.strip())


# The data folder each settings file named when it was first asked.
_chosen_data_dirs: dict[Path, Path] = {}


class Settings(BaseSettings):
    app_name: str = "NekoBooru"
    # Only toggles SQLAlchemy echo (logs every SQL statement). That's very
    # noisy and adds per-query overhead, so it's off by default. Set
    # NEKO_DEBUG=true to re-enable query logging while troubleshooting.
    debug: bool = False

    # Paths. In source mode these default to the checkout; in packaged mode
    # runtime_paths moves generated files into user-writable app data folders.
    # The runtime folders below are properties that read their NEKO_* variable
    # on every access, never fields fixed at first import: under `unittest
    # discover` one process imports this module once, and a frozen config_file
    # let the test suite read and overwrite the owner's real settings.json.
    base_dir: Path = get_base_dir()

    # Thumbnail settings
    thumb_size: int = 300
    thumb_quality: int = 85

    # Upload settings
    max_upload_size: int = 100 * 1024 * 1024  # 100MB, for a clip that is made ready for X
    # New uploads and downloads are refused while less than this is free. 0: never.
    min_free_disk_mb: int = 1024
    max_unfinished_upload_jobs: int = 100  # for each account; they end by themselves after a day
    # One file sent to the server, in one go or in pieces, to a tagger worker too,
    # or fetched from its address or by a fediverse import. These never
    # had a limit, so this only keeps a single request from filling the disk;
    # NEKO_MAX_DIRECT_UPLOAD_SIZE changes it (bytes).
    max_direct_upload_size: int = 4 * 1024 * 1024 * 1024
    # Links users paste are fetched from public hosts only. Set
    # NEKO_ALLOW_PRIVATE_FETCH=true to import from this machine or your network.
    allow_private_fetch: bool = False
    # What a file may be before anything decodes it: the largest phone cameras take 200 megapixels.
    max_media_pixels: int = 200_000_000
    max_video_seconds: int = 12 * 3600
    max_media_streams: int = 32
    # How much memory one FFmpeg may use, on Windows and Linux. 0: as much as it wants.
    media_tool_memory_mb: int = 8192
    # The same for one yt-dlp, which reads whatever page somebody names; not for the FFmpeg it starts.
    ytdlp_memory_mb: int = 1024
    allowed_extensions: set = {".jpg", ".jpeg", ".png", ".gif", ".webm", ".webp", ".mp4"}

    # Optional auto-tagging. Disabled by default because the WD-Tagger stack is
    # large; set NEKO_AUTO_TAGGER_ENABLED=true after installing the optional
    # tagger requirements.
    auto_tagger_enabled: bool = False
    # Where the tagger worker of a managed server runs, such as http://10.0.0.7:8772. There an admin
    # may not enter an address, or the server could be sent to any other in its network.
    tagger_worker_url: str = ""

    # Multi-user auth. The session cookie is marked Secure by itself when the
    # browser came over HTTPS (see trusted_proxies). true marks it always: over
    # plain HTTP browsers then drop it, and nobody can sign in that way.
    session_ttl_days: int = 30
    session_cookie_secure: bool = False

    # What creating the first account asks for on a server others can reach.
    # Empty: a random one, written to the log.
    setup_code: str = ""

    # Server settings
    # Bind to loopback by default so the API is reachable only from this
    # machine. To intentionally serve other devices on your LAN, set
    # NEKO_HOST=0.0.0.0. Sign-in travels over plain HTTP, so ideally put it
    # behind a reverse proxy with HTTPS.
    host: str = "127.0.0.1"
    port: int = 8772
    frontend_port: int = 5173

    # Whoever runs the server, such as a container, also updates and restarts it: the app then
    # refuses to update itself or yt-dlp, restart, install AI packages or move its data folder.
    managed: bool = False

    # Serving a public site.
    # Everyone reaches the site over HTTPS and it stays that way: browsers are told never to
    # use plain HTTP for this address again, and remember that for a year.
    https_only: bool = False
    # The API's documentation: /docs, /redoc and /openapi.json, for anyone who asks.
    api_docs: bool = False
    # What the CDN in front sends in X-Origin-Secret. When set, a request without it is refused,
    # so that nobody goes around the CDN. Empty: everyone is answered.
    origin_secret: SecretStr = SecretStr("")

    # The reverse proxies or CDN in front of the server, as comma-separated
    # addresses or ranges (NEKO_TRUSTED_PROXIES="127.0.0.1,172.16.0.0/12"). Only
    # these are believed when they say who the visitor is (X-Forwarded-For) and
    # that they came over HTTPS (X-Forwarded-Proto). See core/visitor.py.
    trusted_proxies: str = ""

    # Pictures and thumbnails in a bucket of an object storage that speaks S3, in place of the
    # data folder. All but the region and the prefix are needed; only the environment sets them.
    s3_endpoint: str = ""  # https://..., without the bucket
    s3_bucket: str = ""
    s3_region: str = "us-east-1"
    s3_key_id: str = ""
    s3_secret: SecretStr = SecretStr("")
    s3_prefix: str = ""  # a folder in the bucket
    # Thumbnails from there that were asked for lately stay in the cache folder, up to this much. 0: none.
    thumb_cache_mb: int = 512

    # Browser origins allowed to call the API (CORS). Local-only by default:
    # the web UI is served same-origin and the extension/Android app aren't
    # subject to CORS, so nothing here is needed for normal use. Restricting it
    # stops arbitrary websites you visit from scripting requests to your
    # instance. Override with NEKO_CORS_ORIGINS as a comma-separated list to
    # allow the web UI from another device's browser, e.g.
    # NEKO_CORS_ORIGINS="http://192.168.1.50:8772".
    cors_origins: str = (
        "http://localhost:8772,http://127.0.0.1:8772,"
        "http://localhost:5173,http://127.0.0.1:5173,"
        "http://localhost:3000,http://127.0.0.1:3000"
    )

    class Config:
        env_prefix = "NEKO_"
        # A mistake in one setting must not write the others, secrets among them, to the log.
        hide_input_in_errors = True

    @field_validator("trusted_proxies")
    @classmethod
    def refuse_unreadable_networks(cls, value: str) -> str:
        parse_networks(value)
        return value

    @model_validator(mode="after")
    def refuse_half_an_object_storage(self):
        needed = {
            "NEKO_S3_ENDPOINT": self.s3_endpoint,
            "NEKO_S3_BUCKET": self.s3_bucket,
            "NEKO_S3_KEY_ID": self.s3_key_id,
            "NEKO_S3_SECRET": self.s3_secret.get_secret_value(),
        }
        missing = [name for name, value in needed.items() if not value]
        if missing and len(missing) < len(needed):
            raise ValueError(f"Object storage also needs {', '.join(missing)}")
        if self.s3_endpoint and not re.fullmatch(r"https?://[^/?#@\s]+/?", self.s3_endpoint):
            raise ValueError("NEKO_S3_ENDPOINT is an address such as https://s3.example.com, without the bucket")
        return self

    @model_validator(mode="after")
    def set_derived_paths(self):
        server = SettingsManager(self.config_file).get_server_settings()
        if server:
            if not os.environ.get("NEKO_HOST") and server.get("host"):
                self.host = str(server.get("host"))
            if not os.environ.get("NEKO_PORT") and server.get("port"):
                self.port = int(server.get("port"))
            if not os.environ.get("NEKO_FRONTEND_PORT") and server.get("frontendPort"):
                self.frontend_port = int(server.get("frontendPort"))
            if not os.environ.get("NEKO_CORS_ORIGINS") and server.get("corsOrigins"):
                self.cors_origins = str(server.get("corsOrigins"))
        return self

    @property
    def config_dir(self) -> Path:
        return _env_dir("NEKO_CONFIG_DIR") or runtime_paths.config_dir

    @property
    def config_file(self) -> Path:
        explicit = _env_dir("NEKO_CONFIG_FILE")
        if explicit:
            return explicit
        env_dir = _env_dir("NEKO_CONFIG_DIR")
        return env_dir / "settings.json" if env_dir else runtime_paths.config_file

    @property
    def ytdlp_cookies_file(self) -> Path:
        """The sign-in cookies yt-dlp uses, when an admin has uploaded them."""
        return self.config_dir / "ytdlp_cookies.txt"

    @property
    def logs_dir(self) -> Path:
        return _env_dir("NEKO_LOGS_DIR") or runtime_paths.logs_dir

    @property
    def models_dir(self) -> Path:
        return _env_dir("NEKO_MODELS_DIR") or runtime_paths.models_dir

    @property
    def runtimes_dir(self) -> Path:
        return _env_dir("NEKO_RUNTIMES_DIR") or runtime_paths.runtimes_dir

    @property
    def ai_venv_dir(self) -> Path:
        explicit = _env_dir("NEKO_AI_VENV")
        if explicit:
            return explicit
        runtimes = _env_dir("NEKO_RUNTIMES_DIR")
        return runtimes / "python-ai" if runtimes else runtime_paths.ai_venv_dir

    @property
    def cors_origin_list(self) -> list[str]:
        """Parse ``cors_origins`` into a clean list of allowed origins."""
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]
    
    @property
    def data_dir(self) -> Path:
        """Get data directory from settings file or use default."""
        env_override = os.environ.get("NEKO_DATA_DIR")
        if env_override:
            # Read the env var itself rather than runtime_paths.data_dir:
            # runtime_paths is computed once at first import of this process,
            # so a later NEKO_DATA_DIR change (as every test's setUpClass
            # does, under `unittest discover` sharing one process across test
            # classes) would otherwise silently keep resolving to whichever
            # directory was current the first time this module loaded.
            return _resolved(env_override)
        # Fixed for the life of the process: the open database stays where it is, so
        # files must not follow a newly chosen folder before the restart.
        if self.config_file not in _chosen_data_dirs:
            configured_dir = SettingsManager(self.config_file).get_data_dir()
            _chosen_data_dirs[self.config_file] = Path(configured_dir).resolve() if configured_dir else runtime_paths.data_dir
        return _chosen_data_dirs[self.config_file]
    
    @property
    def database_path(self) -> Path:
        """Get database path."""
        return self.data_dir / "nekobooru.db"
    
    @property
    def posts_dir(self) -> Path:
        """Get posts directory."""
        return self.data_dir / "posts"
    
    @property
    def thumbs_dir(self) -> Path:
        """Get thumbs directory."""
        return self.data_dir / "thumbs"
    
    @property
    def uploads_dir(self) -> Path:
        """Get uploads directory."""
        return self.data_dir / "uploads"

    @property
    def cache_dir(self) -> Path:
        """Get cache directory (e.g. on-demand video->gif conversions)."""
        env_override = os.environ.get("NEKO_CACHE_DIR")
        if env_override:
            # See data_dir above: read the env var itself, not via the
            # frozen runtime_paths singleton.
            return _resolved(env_override)
        if runtime_paths.packaged:
            return runtime_paths.cache_dir
        return self.data_dir / "cache"

    def create_data_dirs(self) -> None:
        for folder in (self.data_dir, self.posts_dir, self.thumbs_dir, self.uploads_dir, self.cache_dir):
            folder.mkdir(parents=True, exist_ok=True)


settings = Settings()
follow_settings(settings)

# Ensure directories exist
settings.create_data_dirs()
settings.config_dir.mkdir(parents=True, exist_ok=True)
settings.logs_dir.mkdir(parents=True, exist_ok=True)
settings.models_dir.mkdir(parents=True, exist_ok=True)
settings.runtimes_dir.mkdir(parents=True, exist_ok=True)

# Keep downloaded model weights under NekoBooru's runtime model directory unless
# the user explicitly configured Hugging Face caches themselves.
os.environ.setdefault("HF_HOME", str(settings.models_dir / "huggingface"))
os.environ.setdefault("HUGGINGFACE_HUB_CACHE", str(settings.models_dir / "huggingface" / "hub"))
