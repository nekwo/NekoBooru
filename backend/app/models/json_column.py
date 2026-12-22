"""Reading a column that holds JSON text."""
from __future__ import annotations

import json


def load_json(value: str | None, default):
    """The stored value; ``default`` when the column is empty or damaged."""
    if not value:
        return default
    try:
        return json.loads(value)
    except (TypeError, ValueError):
        return default
