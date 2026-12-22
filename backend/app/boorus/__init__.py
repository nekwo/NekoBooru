"""Every call to an outside booru."""
from .copyrights import copyrights_for_characters
from .exact_matches import find_exact_online_matches
from .gelbooru import delete_gelbooru_credentials, save_gelbooru_credentials
from .outbound import DANBOORU, gelbooru_credentials
from .search import close_media_client
from .suggest import booru_suggest_enabled, suggest_tags
from .tag_names import (
    DANBOORU_USER_AGENT,
    MAX_NAME_LOOKUPS,
    SourceThrottled,
    danbooru_names,
    lookup_e621_name,
    lookup_sankaku_name,
)

__all__ = [
    "booru_suggest_enabled",
    "close_media_client",
    "copyrights_for_characters",
    "DANBOORU",
    "danbooru_names",
    "DANBOORU_USER_AGENT",
    "delete_gelbooru_credentials",
    "find_exact_online_matches",
    "gelbooru_credentials",
    "lookup_e621_name",
    "lookup_sankaku_name",
    "MAX_NAME_LOOKUPS",
    "save_gelbooru_credentials",
    "SourceThrottled",
    "suggest_tags",
]
