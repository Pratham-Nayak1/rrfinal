"""Clean standard-library imports."""

import json
from pathlib import Path


def read_name(path: Path) -> str:
    return json.loads(path.read_text(encoding="utf-8"))["name"]

