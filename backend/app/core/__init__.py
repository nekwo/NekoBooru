"""What every other package stands on: settings, the database, and text and file basics."""
from .background import record_failure, recorded_failures, watched
from .backup import backup_before_upgrade, create_backup
from .config import get_bundle_dir, settings
from .database import Base, async_session, get_db, get_engine
from .hashing import calculate_md5, calculate_sha256
from .managed import refuse_when_managed
from .settings_store import SettingsManager
from .tag_names import booru_spelling, normalize_tag, qualified_display_name
from .version import APP_VERSION

__all__ = [
    "APP_VERSION",
    "Base",
    "SettingsManager",
    "async_session",
    "backup_before_upgrade",
    "booru_spelling",
    "calculate_md5",
    "calculate_sha256",
    "create_backup",
    "get_bundle_dir",
    "get_db",
    "get_engine",
    "normalize_tag",
    "qualified_display_name",
    "record_failure",
    "recorded_failures",
    "refuse_when_managed",
    "settings",
    "watched",
]
