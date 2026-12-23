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
    wait_for_own_worker,
)
from .jobs import end_jobs_of
from .post_tagging import apply_post, preview_post, tag_media_async
from .runtime_installer import ai_venv_python, installed_receipt
from .similar_tags import merge_similar_post_tags
from .tag_later import keep_tagging, queue_posts, tag_afterwards, tag_again, tagging_states
from .vocabularies import vocabulary_names

__all__ = [
    "MIRRORED_MODEL_FLAGS",
    "MODEL_FLAG_KEYS",
    "ai_venv_python",
    "apply_post",
    "delete_post_analysis",
    "end_jobs_of",
    "installed_receipt",
    "keep_tagging",
    "list_post_analysis",
    "load_options",
    "merge_similar_post_tags",
    "merge_with_existing",
    "model_statuses",
    "options_for_request",
    "preview_post",
    "promote_safety",
    "queue_posts",
    "save_analysis_from_result",
    "semantic_analysis_condition",
    "set_manual_description",
    "tag_afterwards",
    "tag_again",
    "tag_media_async",
    "tagging_states",
    "update_post_analysis_description",
    "vocabulary_names",
    "wait_for_own_worker",
]
