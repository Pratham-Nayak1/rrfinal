from pathlib import Path
import os


def path_name(path: Path) -> str:
    return os.fspath(path)

