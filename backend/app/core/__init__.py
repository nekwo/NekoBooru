"""What every other package stands on: settings, the database, and text and file basics."""
from .attempts import AttemptLimit, count_request, SpacedAttempts, take_turn
from .background import record_failure, recorded_failures, watched
from .backup import backup_ahead_of_upgrade, backup_before_job, backup_before_upgrade, create_backup
from .config import get_bundle_dir, settings
from .database import among, async_session, Base, get_db, get_engine
from .disk_room import disk_status, DiskFull, require_disk_room
from .errors_told import unexpected
from .hashing import calculate_md5, calculate_sha256, sha256_and_md5
from .managed import refuse_when_managed
from ..public_addresses import PrivateAddressError, check_public_url, proxy_hosts, refuse_private
from .public_fetch import public_client, read_whole
from ..public_proxy import public_proxy_url
from .server_key import NoServerKey, is_signed_by, public_key, read_signed, sign, sign_for
from .settings_store import once_free, SettingsManager
from .tag_names import NO_MATCH, booru_spelling, match_rank, normalize_tag, qualified_display_name
from .turns import FairSlots, ServerBusy
from .version import APP_VERSION
from .visitor import (
    address_asked,
    bound_to_loopback,
    called_from_this_machine,
    came_over_https,
    came_through_a_proxy,
    visitor_address,
    visitor_network,
)

__all__ = [
    "APP_VERSION",
    "AttemptLimit",
    "Base",
    "DiskFull",
    "FairSlots",
    "NO_MATCH",
    "NoServerKey",
    "PrivateAddressError",
    "ServerBusy",
    "SettingsManager",
    "SpacedAttempts",
    "address_asked",
    "among",
    "async_session",
    "backup_ahead_of_upgrade",
    "backup_before_job",
    "backup_before_upgrade",
    "booru_spelling",
    "bound_to_loopback",
    "calculate_md5",
    "calculate_sha256",
    "called_from_this_machine",
    "came_over_https",
    "came_through_a_proxy",
    "check_public_url",
    "count_request",
    "create_backup",
    "disk_status",
    "get_bundle_dir",
    "get_db",
    "get_engine",
    "is_signed_by",
    "match_rank",
    "normalize_tag",
    "once_free",
    "proxy_hosts",
    "public_client",
    "public_key",
    "public_proxy_url",
    "qualified_display_name",
    "read_signed",
    "read_whole",
    "record_failure",
    "recorded_failures",
    "refuse_private",
    "refuse_when_managed",
    "require_disk_room",
    "settings",
    "sha256_and_md5",
    "sign",
    "sign_for",
    "take_turn",
    "unexpected",
    "visitor_address",
    "visitor_network",
    "watched",
]
