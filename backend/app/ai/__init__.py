"""Tagging media with local models: the taggers, bulk jobs, saved analysis and the AI packages."""
from .analysis import (
    delete_post_analysis,
    list_post_analysis,
    save_analysis_from_result,
    semantic_analysis_condition,
    set_manual_description,
    update_post_analysis_description,
)
from .auto_tagger import (
    MIRRORED_MODEL_FLAGS,
    MODEL_FLAG_KEYS,
    load_options,
    merge_with_existing,
    model_statuses,
    options_for_request,
    promote_safety,
    tag_media,
    validate_options,
)
from .post_tagging import apply_post, preview_post, tag_media_async
from .similar_tags import merge_similar_post_tags
from .vocabularies import vocabulary_names

__all__ = [
    "MIRRORED_MODEL_FLAGS",
    "MODEL_FLAG_KEYS",
    "apply_post",
    "delete_post_analysis",
    "list_post_analysis",
    "load_options",
    "merge_similar_post_tags",
    "merge_with_existing",
    "model_statuses",
    "options_for_request",
    "preview_post",
    "promote_safety",
    "save_analysis_from_result",
    "semantic_analysis_condition",
    "set_manual_description",
    "tag_media",
    "tag_media_async",
    "update_post_analysis_description",
    "validate_options",
    "vocabulary_names",
]
