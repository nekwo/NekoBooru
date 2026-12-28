"""Which models exist: their files, sizes, settings flags and profiles. The Settings page and the extension read it too."""
from __future__ import annotations

from .core import AutoTagOptions, DEFAULT_SEMANTIC_PROMPT


WD_MODEL_ID = "SmilingWolf/wd-eva02-large-tagger-v3"

# CL Tagger v2 ships one subfolder per checkpoint; pin the version we support so
# downloads stay small and the vocabulary always matches the ONNX graph.
CL_MODEL_ID = "cella110n/cl_tagger_v2"

CL_MODEL_VERSION = "v2_01a"
CL_ONNX_FILE = f"{CL_MODEL_VERSION}/model.onnx"
CL_ONNX_DATA_FILE = f"{CL_MODEL_VERSION}/model.onnx.data"
CL_VOCAB_FILE = f"{CL_MODEL_VERSION}/model_vocabulary.json"
CL_METADATA_FILE = f"{CL_MODEL_VERSION}/model_metadata.json"
CL_IMAGE_SIZE = 384
CAMIE_METADATA_FILE = "camie-tagger-v2-metadata.json"

# The model card recommends 0.55 for practical tagging; the per-tag best_thr
# table maximizes F1 but over-tags badly across a 108k-tag vocabulary.
CL_MIN_THRESHOLD = 0.55

CL_RATING_WORDS = {"general", "sensitive", "questionable", "explicit"}
CL_QUALITY_WORDS = {"best quality", "normal quality", "bad quality", "worst quality", "best", "normal", "bad", "worst"}

# Haruka Tagger ships a plain ONNX export next to the safetensors.
HARUKA_MODEL_ID = "KaraKaraWitch/haruka-tagger"

HARUKA_ONNX_FILE = "haruka-tagger.onnx"
HARUKA_METADATA_FILE = "haruka-tagger_metadata.json"
HARUKA_IMAGE_SIZE = 448

# The same model GPTQ-packed for foidfinder's WebGPU/MLX runtimes. onnxruntime cannot
# read it: taggers/haruka_lite.py rewrites it the first time it is loaded.
HARUKA_LITE_MODEL_ID = "alpindale/haruka-compressed"

HARUKA_LITE_WEIGHTS_FILE = "model.safetensors"
HARUKA_LITE_CONFIG_FILE = "config.json"
WHISPER_MAX_AUDIO_SECONDS = 30
QWEN_MIN_FREE_VRAM_GB = 18.0
QWEN_ANALYSIS_MAX_SIDE = 900
QWEN_VIDEO_FPS = 2.0
QWEN_MAX_NEW_TOKENS = 512
QWEN_GGUF_MAX_TOKENS = 512
QWEN_GGUF_REPO_ID = "Qwen/Qwen3-VL-8B-Instruct-GGUF"
QWEN_GGUF_REVISION = "f982a07559d4a2f6c8744d840bf6fccab30eea96"
QWEN_GGUF_MMPROJ_FILE = "mmproj-Qwen3VL-8B-Instruct-F16.gguf"

QWEN_GGUF_FILE_SIZES = {
    "Qwen3VL-8B-Instruct-Q4_K_M.gguf": 5_027_784_800,
    "Qwen3VL-8B-Instruct-Q8_0.gguf": 8_709_519_456,
    "mmproj-Qwen3VL-8B-Instruct-F16.gguf": 1_159_029_824,
}

QWEN_SEMANTIC_MODEL_IDS = {"qwen", "qwen_gguf_q4", "qwen_gguf_q8"}

# The same weights again, for repos that have model.safetensors too, which transformers takes first.
_OTHER_WEIGHT_FORMATS = ["*.msgpack", "*.h5", "pytorch_model*.bin"]

# "revision" is the commit a model is downloaded at, so that what somebody changes in its repo
# later reaches nobody before it was looked at here. One downloaded at another is used as it is.
MODEL_REGISTRY = {
    "wd": {
        "id": "wd",
        "name": "WD Tagger",
        "repoId": WD_MODEL_ID,
        "revision": "b25b82a03f7282e41aa2f257a52c7583b710bd1c",
        "expectedTotalBytes": 1_260_744_467,
        "purpose": "Booru-style image and sampled video-frame tags",
        "downloadSize": "~1.2 GB",
        "vramRequirement": "~0.5-1.5 GB",
        "status": "tagging_ready",
        "allowPatterns": ["model.onnx", "selected_tags.csv"],
    },
    "pixai": {
        "id": "pixai",
        "name": "PixAI Tagger v0.9",
        "repoId": "deepghs/pixai-tagger-v0.9-onnx",
        "revision": "d8cf666911a2c3d10d586d7823259192313c7eb7",
        "purpose": "Fast Danbooru-style anime/illustration tags from PixAI Tagger v0.9",
        "downloadSize": "~1.3 GB",
        "vramRequirement": "~0.5-1.5 GB",
        "status": "tagging_ready",
        "allowPatterns": None,
        "requiredFileKinds": ["onnx", "tags"],
        "expectedTotalBytes": 1_272_005_678,
        "characterThreshold": 0.85,
    },
    "camie": {
        "id": "camie",
        "name": "Camie Tagger v2",
        "repoId": "Camais03/camie-tagger-v2",
        "revision": "7d40c1b85b86ab4f607b2caf26b1b50c99db743e",
        "expectedTotalBytes": 796_755_507,
        "purpose": "Anime character, copyright, artist, rating, and broad tag coverage",
        "downloadSize": "~800 MB",
        "vramRequirement": "~0.5-2 GB",
        "status": "tagging_ready",
        "allowPatterns": ["camie-tagger-v2.onnx", CAMIE_METADATA_FILE],
        "requiredFiles": ["camie-tagger-v2.onnx", CAMIE_METADATA_FILE],
    },
    "cl": {
        "id": "cl",
        "name": "CL Tagger v2",
        "repoId": CL_MODEL_ID,
        "revision": "b57909b8e9c63f71e208a26473e7aabdf45ed6b6",
        "purpose": "SigLIP2 Danbooru tagger with a 108k-tag character/copyright/general vocabulary",
        "downloadSize": "~2.3 GB",
        "vramRequirement": "~2-3 GB",
        "status": "tagging_ready",
        "version": CL_MODEL_VERSION,
        # Gated repo (auto-approved): the user has to accept the license on the
        # model page once and save a Hugging Face token before downloading.
        "gated": True,
        "gatedUrl": f"https://huggingface.co/{CL_MODEL_ID}",
        # Large and gated, so keep it out of "Download all" — it would fail the
        # whole batch for anyone who has not accepted the license yet.
        "downloadAll": False,
        "allowPatterns": [CL_ONNX_FILE, CL_ONNX_DATA_FILE, CL_VOCAB_FILE, CL_METADATA_FILE],
        "requiredFiles": [CL_ONNX_FILE, CL_ONNX_DATA_FILE, CL_VOCAB_FILE],
        "expectedTotalBytes": 2_227_031_325,
        "generalThreshold": CL_MIN_THRESHOLD,
        "characterThreshold": CL_MIN_THRESHOLD,
    },
    "haruka": {
        "id": "haruka",
        "name": "Haruka Tagger",
        "repoId": HARUKA_MODEL_ID,
        "revision": "a65f3de8a32da3a40eec6b41bd45b47ad1a1e7be",
        "purpose": "EVA02 Danbooru tagger with a 98k-tag general/character/copyright/artist vocabulary",
        "downloadSize": "~835 MB",
        "vramRequirement": "~1-2 GB",
        "status": "tagging_ready",
        "allowPatterns": [HARUKA_ONNX_FILE, HARUKA_METADATA_FILE],
        "requiredFiles": [HARUKA_ONNX_FILE, HARUKA_METADATA_FILE],
        "expectedTotalBytes": 834_984_468,
    },
    "haruka_lite": {
        "id": "haruka_lite",
        "name": "Haruka Lite",
        "repoId": HARUKA_LITE_MODEL_ID,
        "revision": "a8f66736df6402548d96ab432af77b0b1fa02fe5",
        "purpose": "Haruka Tagger at 8 bits: nearly the same tags in a third of the memory",
        "downloadSize": "~190 MB",
        "vramRequirement": "~0.5-1.2 GB",
        "status": "tagging_ready",
        "allowPatterns": [HARUKA_LITE_WEIGHTS_FILE, HARUKA_LITE_CONFIG_FILE],
        "requiredFiles": [HARUKA_LITE_WEIGHTS_FILE, HARUKA_LITE_CONFIG_FILE],
        "expectedTotalBytes": 189_864_198,
        # The same model as "haruka": one of the two is enough.
        "downloadAll": False,
    },
    "qwen": {
        "id": "qwen",
        "name": "Qwen2.5-VL 7B Instruct",
        "repoId": "Qwen/Qwen2.5-VL-7B-Instruct",
        "revision": "cc594898137f460bfe9f0759e9844b3ce807cfb5",
        "expectedTotalBytes": 16_595_981_281,
        "purpose": "Semantic video/edit understanding, political context, and natural-language evidence",
        "downloadSize": "~15-17 GB",
        "vramRequirement": "~14-18 GB fp16, 24 GB comfortable",
        "status": "tagging_ready",
        "role": "semantic",
        "backend": "transformers",
        "downloadAll": True,
        "allowPatterns": None,
        "requiredFiles": ["config.json"],
        "requiredFileKinds": ["weights"],
    },
    "qwen_gguf_q4": {
        "id": "qwen_gguf_q4",
        "name": "Qwen3-VL 8B GGUF Q4",
        "repoId": QWEN_GGUF_REPO_ID,
        "revision": QWEN_GGUF_REVISION,
        "purpose": "Fast local semantic image/video-frame understanding through llama.cpp GGUF",
        "downloadSize": "~6.4 GB",
        "vramRequirement": "~6-8 GB, 8-12 GB comfortable",
        "status": "tagging_ready",
        "role": "semantic",
        "backend": "gguf",
        "quantization": "Q4_K_M",
        "downloadAll": False,
        "storage": "local_files",
        "allowPatterns": ["Qwen3VL-8B-Instruct-Q4_K_M.gguf", QWEN_GGUF_MMPROJ_FILE],
        "requiredFiles": ["Qwen3VL-8B-Instruct-Q4_K_M.gguf", QWEN_GGUF_MMPROJ_FILE],
        "fileSizes": QWEN_GGUF_FILE_SIZES,
    },
    "qwen_gguf_q8": {
        "id": "qwen_gguf_q8",
        "name": "Qwen3-VL 8B GGUF Q8",
        "repoId": QWEN_GGUF_REPO_ID,
        "revision": QWEN_GGUF_REVISION,
        "purpose": "Higher-quality local semantic image/video-frame understanding through llama.cpp GGUF",
        "downloadSize": "~10.0 GB",
        "vramRequirement": "~10-12 GB, 12-16 GB comfortable",
        "status": "tagging_ready",
        "role": "semantic",
        "backend": "gguf",
        "quantization": "Q8_0",
        "downloadAll": False,
        "storage": "local_files",
        "allowPatterns": ["Qwen3VL-8B-Instruct-Q8_0.gguf", QWEN_GGUF_MMPROJ_FILE],
        "requiredFiles": ["Qwen3VL-8B-Instruct-Q8_0.gguf", QWEN_GGUF_MMPROJ_FILE],
        "fileSizes": QWEN_GGUF_FILE_SIZES,
    },
    "ocr": {
        "id": "ocr",
        "name": "TrOCR Printed",
        "repoId": "microsoft/trocr-base-printed",
        "revision": "93450be3f1ed40a930690d951ef3932687cc1892",
        "expectedTotalBytes": 1_334_750_239,
        "purpose": "Text extraction from meme/edit frames and subtitles",
        "downloadSize": "~1.3 GB",
        "vramRequirement": "~1-2 GB",
        "status": "tagging_ready",
        "allowPatterns": None,
        "ignorePatterns": _OTHER_WEIGHT_FORMATS,
        "requiredFiles": ["config.json", "model.safetensors", "preprocessor_config.json"],
    },
    "whisper": {
        "id": "whisper",
        "name": "Whisper Small",
        "repoId": "openai/whisper-small",
        "revision": "973afd24965f72e36ca33b3055d56a652f456b4d",
        "expectedTotalBytes": 971_389_528,
        "purpose": "Speech/audio transcript signals for AMVs and edits",
        "downloadSize": "~1 GB",
        "vramRequirement": "~1-2 GB",
        "status": "tagging_ready",
        "allowPatterns": None,
        "ignorePatterns": _OTHER_WEIGHT_FORMATS,
        "requiredFiles": ["config.json"],
        "requiredFileKinds": ["weights"],
    },
}

# --- The model registry the UIs read --------------------------------------
# One owner for what the Settings, post, upload and batch views and the
# browser extension used to hand-copy: which AutoTagOptions flag turns each
# model on, the default-stack rows, the runtime packages each model needs,
# and the Anime / Realistic profile stacks. Served by GET /api/auto-tags/registry.

# model id -> (flag key, pipeline label, pipeline description, runtime packages)
_MODEL_PIPELINE = {
    "wd": ("wdEnabled", "Enable by default for booru tags",
           "Runs on images and sampled video frames. Best baseline for visual library tags.",
           ("onnxruntime", "numpy", "pillow")),
    "pixai": ("pixaiEnabled", "Enable by default for PixAI anime tags",
              "Runs fast PixAI/Danbooru anime tags on images and sampled video frames.",
              ("onnxruntime", "numpy", "pillow")),
    "camie": ("characterModelEnabled", "Enable by default for character/source tags",
              "Adds anime characters, copyright/source tags, artist tags, and rating evidence.",
              ("onnxruntime", "numpy", "pillow")),
    "cl": ("clEnabled", "Enable by default for CL Tagger v2 tags",
           "SigLIP2 tagger with a 108k-tag Danbooru vocabulary. Gated model: accept its licence on Hugging Face "
           "and save a token before downloading.",
           ("onnxruntime", "numpy", "pillow")),
    "haruka": ("harukaEnabled", "Enable by default for Haruka Tagger tags",
               "EVA02 tagger with a 98k-tag Danbooru vocabulary covering characters, copyrights and artists.",
               ("onnxruntime", "numpy", "pillow")),
    "haruka_lite": ("harukaLiteEnabled", "Enable by default for Haruka Lite tags",
                    "Haruka Tagger for machines with little memory. Use it instead of Haruka Tagger, not next to it.",
                    ("onnxruntime", "numpy", "pillow")),
    "qwen": ("qwenEnabled", "Enable by default for semantic tags",
             "Uses image plus OCR/transcript context for higher-level edit and scene meaning.",
             ("transformers", "torch", "qwen_vl_utils")),
    "qwen_gguf_q4": ("qwenEnabled", "Enable by default for semantic tags",
                     "Uses Qwen3-VL GGUF Q4 through llama.cpp for faster low-memory semantic tags.",
                     ("llama_cpp",)),
    "qwen_gguf_q8": ("qwenEnabled", "Enable by default for semantic tags",
                     "Uses Qwen3-VL GGUF Q8 through llama.cpp for higher-quality semantic tags.",
                     ("llama_cpp",)),
    "ocr": ("ocrEnabled", "Enable by default for text extraction",
            "Reads visible captions, subtitles, and meme text from representative frames.",
            ("transformers", "torch")),
    "whisper": ("whisperEnabled", "Enable by default for audio transcripts",
                "Extracts speech from video audio for AMVs, edits, narration, and spoken context.",
                ("transformers", "transformers_pipeline", "torch")),
}

for _model_id, (_key, _label, _description, _packages) in _MODEL_PIPELINE.items():
    MODEL_REGISTRY[_model_id].update(
        settingKey=_key,
        pipelineLabel=_label,
        pipelineDescription=_description,
        runtimePackages=list(_packages),
    )

del _model_id, _key, _label, _description, _packages

# The default-stack rows, in display order. "label" is the short form used in
# stack summaries; "lookup" marks a row that is not a model (no profile carries
# it as a model, and the batch panel leaves it out).
MODEL_FLAGS = (
    {"key": "wdEnabled", "name": "WD Tagger", "label": "WD",
     "description": "Broad booru-style image and sampled video-frame tags."},
    {"key": "pixaiEnabled", "name": "PixAI Tagger v0.9", "label": "PixAI",
     "description": "Fast PixAI/Danbooru anime and illustration tags."},
    {"key": "characterModelEnabled", "name": "Camie Tagger v2", "label": "Camie",
     "description": "Anime character, copyright/source, artist, and rating tags."},
    {"key": "clEnabled", "name": "CL Tagger v2", "label": "CL",
     "description": "SigLIP2 Danbooru tagger with a 108k-tag character/copyright/general vocabulary."},
    {"key": "harukaEnabled", "name": "Haruka Tagger", "label": "Haruka",
     "description": "EVA02 Danbooru tagger with a 98k-tag vocabulary covering characters, copyrights and artists."},
    {"key": "harukaLiteEnabled", "name": "Haruka Lite", "label": "Haruka Lite",
     "description": "Haruka Tagger in a third of the memory, with nearly the same tags. Use it instead of the full one."},
    {"key": "booruLookupEnabled", "name": "Booru series lookup", "label": "Booru lookup", "lookup": True,
     "description": "Look a recognised character up on Danbooru and add its series. Makes a network call; "
                    "results are cached."},
    {"key": "qwenEnabled", "name": "Qwen semantic backend", "label": "Qwen",
     "description": "Higher-level semantic analysis using the selected Qwen backend."},
    {"key": "ocrEnabled", "name": "TrOCR Printed", "label": "OCR",
     "description": "Visible captions, subtitles, and meme text from images or frames."},
    {"key": "whisperEnabled", "name": "Whisper Small", "label": "audio", "videoOnly": True,
     "description": "Speech, music, and audio transcript signals from videos."},
)

# Stored next to a flag and always equal to it.
MIRRORED_MODEL_FLAGS = {"semanticPoliticalEnabled": "qwenEnabled"}

MODEL_FLAG_KEYS = tuple(flag["key"] for flag in MODEL_FLAGS) + tuple(MIRRORED_MODEL_FLAGS)

# The built-in Anime / Realistic stacks, used until the user saves their own,
# and the thresholds each profile runs with.
PROFILE_MODEL_DEFAULTS = {
    "anime": {"wdEnabled": False, "pixaiEnabled": True, "characterModelEnabled": True, "clEnabled": False,
              "harukaEnabled": False, "harukaLiteEnabled": False, "booruLookupEnabled": False, "qwenEnabled": False,
              "ocrEnabled": True, "whisperEnabled": True},
    "realistic": {"wdEnabled": True, "pixaiEnabled": False, "characterModelEnabled": False, "clEnabled": False,
                  "harukaEnabled": False, "harukaLiteEnabled": False, "booruLookupEnabled": False, "qwenEnabled": False,
                  "ocrEnabled": True, "whisperEnabled": True},
}

PROFILE_TUNING = {
    "anime": {"generalThreshold": 0.35, "characterThreshold": 0.45, "maxTags": 40, "videoMaxTags": 40,
              "videoMaxFrames": 4},
    "realistic": {"generalThreshold": 0.5, "characterThreshold": 0.6, "maxTags": 18, "videoMaxTags": 20,
                  "videoMaxFrames": 4},
}

# Flags a profile turns off when Qwen runs: on Realistic, Qwen replaces WD.
PROFILE_QWEN_REPLACES = {"anime": (), "realistic": ("wdEnabled",)}


def model_registry_payload() -> dict:
    defaults = AutoTagOptions()
    flags = [{**flag, "defaultEnabled": getattr(defaults, flag["key"])} for flag in MODEL_FLAGS]
    profiles = {}
    for profile_id, stack in PROFILE_MODEL_DEFAULTS.items():
        models = {**stack}
        for mirror, source in MIRRORED_MODEL_FLAGS.items():
            models[mirror] = models[source]
        profiles[profile_id] = {
            "models": models,
            "tuning": dict(PROFILE_TUNING[profile_id]),
            "qwenReplaces": list(PROFILE_QWEN_REPLACES[profile_id]),
        }
    return {
        "flags": flags,
        "flagKeys": list(MODEL_FLAG_KEYS),
        "mirroredFlags": dict(MIRRORED_MODEL_FLAGS),
        "models": [
            {
                key: meta.get(key)
                for key in ("id", "name", "repoId", "purpose", "downloadSize", "vramRequirement", "role",
                            "settingKey", "pipelineLabel", "pipelineDescription", "runtimePackages")
                if meta.get(key) is not None
            }
            for meta in MODEL_REGISTRY.values()
        ],
        "profiles": profiles,
        # What the Settings page puts back when the instructions are reset.
        "defaultSemanticPrompt": DEFAULT_SEMANTIC_PROMPT,
    }


# The taggers that build an onnxruntime session (see create_onnx_session), and
# so the ones a faulted CUDA context can be recovered for by rebuilding on CPU.
ONNX_TAGGER_MODEL_IDS = ("wd", "pixai", "camie", "cl", "haruka", "haruka_lite")
