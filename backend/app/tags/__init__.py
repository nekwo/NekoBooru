"""Tags, their aliases and categories, and putting them on posts."""
from .aliases import TagAliasConflict, alias_tag, log_posts_with_tag
from .apply import (
    SOCIAL_USER_TAG,
    change_tags_of_post,
    process_tags_for_post,
    replace_tags_for_post,
    replace_tags_of_posts,
    take_tags_off,
)
from .entity_cleanup import clean_entity_tags
from .lookup import alias_targets, when_made
from .search import suggest_tags_of

__all__ = [
    "SOCIAL_USER_TAG",
    "TagAliasConflict",
    "alias_tag",
    "alias_targets",
    "change_tags_of_post",
    "clean_entity_tags",
    "log_posts_with_tag",
    "process_tags_for_post",
    "replace_tags_for_post",
    "replace_tags_of_posts",
    "suggest_tags_of",
    "take_tags_off",
    "when_made",
]
