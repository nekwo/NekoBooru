"""Every call to an outside booru."""
from .copyrights import copyrights_for_characters
from .exact_matches import find_exact_online_matches
from .finding import ask_about, boorus_added_by, find_boorus, send_application, send_move
from .gelbooru import delete_gelbooru_credentials, save_gelbooru_credentials
from .gelbooru_media import close_media_client
from .hosts import is_booru_address
from .listed import listed_boorus
from .moved import MOVED, Move, NotProven, ask_for_key, carry_over, confirm, read_move
from .other_answers import may_be_a_link, one_line
from .other_servers import (
    BOORU_NAME,
    BooruAddress,
    BooruGone,
    Refused,
    close_other_servers,
    read_booru_address,
    read_server_address,
)
from .outbound import gelbooru_credentials
from .regular_looks import check_loop
from .saved import original_of
from .suggest import BooruTags, booru_suggest_enabled, suggest_tags
from .tag_names import (
    MAX_NAME_LOOKUPS,
    SourceThrottled,
    danbooru_names,
    fetch_danbooru_aliases,
    lookup_e621_name,
    lookup_sankaku_name,
)

__all__ = [
    "BOORU_NAME",
    "BooruAddress",
    "BooruGone",
    "BooruTags",
    "MOVED",
    "Move",
    "NotProven",
    "Refused",
    "ask_about",
    "ask_for_key",
    "booru_suggest_enabled",
    "boorus_added_by",
    "carry_over",
    "check_loop",
    "close_media_client",
    "close_other_servers",
    "confirm",
    "copyrights_for_characters",
    "danbooru_names",
    "delete_gelbooru_credentials",
    "fetch_danbooru_aliases",
    "find_boorus",
    "find_exact_online_matches",
    "gelbooru_credentials",
    "is_booru_address",
    "listed_boorus",
    "lookup_e621_name",
    "lookup_sankaku_name",
    "MAX_NAME_LOOKUPS",
    "may_be_a_link",
    "one_line",
    "original_of",
    "read_booru_address",
    "read_move",
    "read_server_address",
    "save_gelbooru_credentials",
    "send_application",
    "send_move",
    "SourceThrottled",
    "suggest_tags",
]
