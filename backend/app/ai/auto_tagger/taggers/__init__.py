"""The taggers themselves: each reads a picture or sound with one model and says what it found."""
from .catalog import tagger_for_model, vocabulary_tags
from .media_io import (
    analyze_qwen_image,
    analyze_qwen_video_frames,
    extract_video_frames_at_timestamps,
    frame_timestamps,
    sample_qwen_video_frames,
    sample_video_frames,
)
from .media_taggers import ocr_tagger, whisper_tagger
from .onnx_taggers import wd_tagger
from .semantic import add_visual_tag_hints

__all__ = [
    "add_visual_tag_hints",
    "analyze_qwen_image",
    "analyze_qwen_video_frames",
    "extract_video_frames_at_timestamps",
    "frame_timestamps",
    "ocr_tagger",
    "sample_qwen_video_frames",
    "sample_video_frames",
    "tagger_for_model",
    "vocabulary_tags",
    "wd_tagger",
    "whisper_tagger",
]
