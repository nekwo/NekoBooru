"""The steps an upload job shows, and how far along each one is."""
from __future__ import annotations

from datetime import datetime



def new_stages(operation: str) -> list[dict]:
    definitions = {
        "probe": [("validate", "Validate URL"), ("tools", "Check media tools"), ("metadata", "Read source metadata")],
        "sample": [("resolve", "Resolve formats"), ("download", "Download selected range"), ("proxy", "Encode preview"), ("thumbnails", "Build timeline"), ("waveform", "Build waveform"), ("verify", "Verify preview")],
        "render": [("resolve", "Resolve formats"), ("download", "Download selected range"), ("pass1", "Encode pass 1"), ("pass2", "Encode pass 2"), ("verify", "Verify final clip"), ("register", "Register artifact")],
        "upload": [("validate", "Validate local file"), ("transfer", "Upload file"), ("register", "Register upload")],
        "direct": [("resolve", "Resolve direct URL"), ("download", "Download media"), ("register", "Register upload")],
        "fediverse": [("resolve", "Resolve post"), ("attachments", "Discover attachments"), ("download", "Download attachments"), ("register", "Register uploads")],
        "publish": [("validate", "Validate reviewed clip"), ("hash", "Hash and duplicate check"), ("store", "Store media"), ("inspect", "Inspect media"), ("thumbnail", "Generate thumbnail"), ("phash", "Generate similarity hash"), ("ai", "Run optional AI tagging"), ("commit", "Commit post")],
    }
    return [
        {
            "id": key,
            "label": label,
            "state": "pending",
            "progress": 0,
            "detail": "",
            "startedAt": None,
            "completedAt": None,
        }
        for key, label in definitions[operation]
    ]


def completed_stages(operation: str) -> list[dict]:
    timestamp = datetime.utcnow().isoformat()
    return [
        {**stage, "state": "completed", "progress": 100, "startedAt": timestamp, "completedAt": timestamp}
        for stage in new_stages(operation)
    ]


def stage_progress(operation: str, stage_id: str, overall: float) -> int:
    ranges = {
        "probe": {"validate": (0, 10), "tools": (10, 20), "metadata": (20, 100)},
        "sample": {"resolve": (0, 10), "download": (10, 55), "proxy": (55, 75), "thumbnails": (75, 90), "waveform": (90, 95), "verify": (95, 100)},
        "render": {"resolve": (0, 5), "download": (5, 45), "pass1": (45, 65), "pass2": (65, 90), "verify": (90, 95), "register": (95, 100)},
        "publish": {"validate": (0, 15), "hash": (15, 25), "store": (25, 35), "inspect": (35, 45), "thumbnail": (45, 55), "phash": (55, 65), "ai": (65, 90), "commit": (90, 100)},
        "upload": {"validate": (0, 10), "transfer": (10, 90), "register": (90, 100)},
        "direct": {"resolve": (0, 10), "download": (10, 90), "register": (90, 100)},
        "fediverse": {"resolve": (0, 20), "attachments": (20, 30), "download": (30, 90), "register": (90, 100)},
    }
    start, end = ranges.get(operation, {}).get(stage_id, (0, 100))
    if end <= start:
        return 0
    return max(0, min(99, round((overall - start) / (end - start) * 100)))
